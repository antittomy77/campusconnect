from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_POST

from apps.academics.forms import (
    DepartmentForm,
    StudentCreateForm,
    StudentEditForm,
    SubjectForm,
    TeacherCreateForm,
    TeacherEditForm,
    TeachingAssignmentForm,
)
from apps.academics.models import Department, Subject, TeachingAssignment
from apps.academics.selectors import (
    get_manageable_departments,
    get_scoped_students_queryset,
    get_scoped_subjects_queryset,
    get_scoped_teachers_queryset,
    get_scoped_teaching_assignments_queryset,
    get_student_for_admin_or_403,
    get_subject_for_admin_or_403,
    get_teacher_for_admin_or_403,
    get_teaching_assignment_for_admin_or_403,
)
from apps.academics.services import (
    create_student_record,
    create_teacher_record,
    toggle_student_account_status,
    toggle_teacher_account_status,
    update_student_record,
    update_teacher_record,
)
from apps.accounts.audit import log_security_event
from apps.accounts.models import RoleAssignment, StudentProfile, TeacherProfile
from apps.accounts.permissions import role_required


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def department_list_view(request):
    approved_dept_admins_prefetch = Prefetch(
        'role_assignments',
        queryset=RoleAssignment.objects.filter(
            role=RoleAssignment.Role.DEPT_ADMIN,
            status=RoleAssignment.Status.APPROVED,
        ).select_related('user'),
        to_attr='approved_dept_admins',
    )
    departments = (
        Department.objects.prefetch_related(approved_dept_admins_prefetch)
        .annotate(
            dept_admin_count=Count(
                'role_assignments',
                filter=Q(
                    role_assignments__role=RoleAssignment.Role.DEPT_ADMIN,
                    role_assignments__status=RoleAssignment.Status.APPROVED,
                ),
                distinct=True,
            ),
            teacher_count=Count('teachers', distinct=True),
            student_count=Count('students', distinct=True),
        )
        .order_by('code')
    )
    return render(request, 'academics/department_list.html', {'departments': departments})


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def department_create_view(request):
    if request.method == 'POST':
        form = DepartmentForm(request.POST)
        if form.is_valid():
            department = form.save(commit=False)
            department.created_by = request.user
            department.save()
            log_security_event(
                actor=request.user,
                action='DEPARTMENT_CREATED',
                target_model='Department',
                target_id=department.pk,
                details={'code': department.code, 'name': department.name},
                request=request,
            )
            messages.success(request, f'Department "{department}" created.')
            return redirect('academics:department_list')
    else:
        form = DepartmentForm()
    return render(
        request,
        'academics/department_form.html',
        {'form': form, 'page_title': 'Create Department', 'submit_label': 'Create Department'},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def department_edit_view(request, pk):
    department = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        form = DepartmentForm(request.POST, instance=department)
        if form.is_valid():
            department = form.save()
            log_security_event(
                actor=request.user,
                action='DEPARTMENT_UPDATED',
                target_model='Department',
                target_id=department.pk,
                details={'code': department.code, 'name': department.name, 'is_active': department.is_active},
                request=request,
            )
            messages.success(request, f'Department "{department}" updated.')
            return redirect('academics:department_list')
    else:
        form = DepartmentForm(instance=department)
    return render(
        request,
        'academics/department_form.html',
        {
            'form': form,
            'department': department,
            'page_title': f'Edit Department: {department.code}',
            'submit_label': 'Save Changes',
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
@require_POST
def department_toggle_status_view(request, pk):
    department = get_object_or_404(Department, pk=pk)
    department.is_active = not department.is_active
    department.save()
    log_security_event(
        actor=request.user,
        action='DEPARTMENT_STATUS_TOGGLED',
        target_model='Department',
        target_id=department.pk,
        details={'code': department.code, 'is_active': department.is_active},
        request=request,
    )
    state_label = 'activated' if department.is_active else 'deactivated'
    messages.info(request, f'Department "{department.code}" has been {state_label}.')
    return redirect('academics:department_list')


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def student_list_view(request):
    search = request.GET.get('q', '').strip()
    dept_filter = request.GET.get('department', '').strip()
    year_filter = request.GET.get('year', '').strip()
    status_filter = request.GET.get('status', '').strip()

    department_id = int(dept_filter) if dept_filter.isdigit() else None
    year_val = int(year_filter) if year_filter.isdigit() else None

    students = get_scoped_students_queryset(
        request.user,
        search=search,
        department_id=department_id,
        year=year_val,
        status=status_filter,
    )
    manageable_depts = get_manageable_departments(request.user, active_only=False)

    return render(
        request,
        'academics/student_list.html',
        {
            'students': students,
            'manageable_depts': manageable_depts,
            'search': search,
            'dept_filter': dept_filter,
            'year_filter': year_filter,
            'status_filter': status_filter,
            'year_choices': StudentProfile.YEAR_CHOICES,
            'status_choices': StudentProfile.Status.choices,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def student_create_view(request):
    allowed_departments = get_manageable_departments(request.user, active_only=True)
    if not allowed_departments.exists():
        messages.error(request, 'No active departments are available to enroll a student.')
        return redirect('academics:student_list')

    activation_url = None
    created_student = None

    if request.method == 'POST':
        form = StudentCreateForm(request.POST, allowed_departments=allowed_departments)
        if form.is_valid():
            created_student = create_student_record(
                actor=request.user,
                data=form.cleaned_data,
                request=request,
            )
            if form.cleaned_data['activation_mode'] == 'LINK':
                uidb64 = urlsafe_base64_encode(force_bytes(created_student.user.pk))
                token = default_token_generator.make_token(created_student.user)
                activation_url = request.build_absolute_uri(
                    reverse('accounts:activate', kwargs={'uidb64': uidb64, 'token': token})
                )
            messages.success(
                request,
                f'Student "{created_student.user.display_name}" ({created_student.register_number}) added successfully.',
            )
            form = StudentCreateForm(allowed_departments=allowed_departments)
    else:
        form = StudentCreateForm(allowed_departments=allowed_departments)

    return render(
        request,
        'academics/student_form.html',
        {
            'form': form,
            'page_title': 'Add Student',
            'submit_label': 'Add Student',
            'is_edit': False,
            'activation_url': activation_url,
            'created_student': created_student,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def student_edit_view(request, pk):
    student_profile = get_student_for_admin_or_403(request.user, pk)
    allowed_departments = get_manageable_departments(request.user, active_only=True)
    # Include student's current department in case it was deactivated
    allowed_departments = (allowed_departments | Department.objects.filter(pk=student_profile.department_id)).distinct()

    if request.method == 'POST':
        form = StudentEditForm(
            request.POST,
            allowed_departments=allowed_departments,
            student_profile=student_profile,
        )
        if form.is_valid():
            update_student_record(
                actor=request.user,
                student_profile=student_profile,
                data=form.cleaned_data,
                request=request,
            )
            messages.success(
                request,
                f'Updated student "{student_profile.user.display_name}" ({student_profile.register_number}).',
            )
            return redirect('academics:student_list')
    else:
        form = StudentEditForm(
            allowed_departments=allowed_departments,
            student_profile=student_profile,
            initial={
                'register_number': student_profile.register_number,
                'full_name': student_profile.user.full_name,
                'email': student_profile.user.email,
                'phone': student_profile.user.phone,
                'department': student_profile.department,
                'admission_year': student_profile.admission_year,
                'current_year': student_profile.current_year,
                'semester': student_profile.semester,
                'division_name': student_profile.class_division.division_name,
                'status': student_profile.status,
            },
        )

    return render(
        request,
        'academics/student_form.html',
        {
            'form': form,
            'student_profile': student_profile,
            'page_title': f'Edit Student: {student_profile.register_number}',
            'submit_label': 'Save Changes',
            'is_edit': True,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
@require_POST
def student_toggle_status_view(request, pk):
    student_profile = get_student_for_admin_or_403(request.user, pk)
    activated = toggle_student_account_status(
        actor=request.user,
        student_profile=student_profile,
        request=request,
    )
    if activated:
        messages.success(
            request,
            f'Student account "{student_profile.register_number}" has been activated.',
        )
    else:
        messages.warning(
            request,
            f'Student account "{student_profile.register_number}" has been deactivated.',
        )
    return redirect('academics:student_list')


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def teacher_list_view(request):
    search = request.GET.get('q', '').strip()
    dept_filter = request.GET.get('department', '').strip()
    status_filter = request.GET.get('status', '').strip()

    department_id = int(dept_filter) if dept_filter.isdigit() else None

    teachers = get_scoped_teachers_queryset(
        request.user,
        search=search,
        department_id=department_id,
        status=status_filter,
    )
    manageable_depts = get_manageable_departments(request.user, active_only=False)

    return render(
        request,
        'academics/teacher_list.html',
        {
            'teachers': teachers,
            'manageable_depts': manageable_depts,
            'search': search,
            'dept_filter': dept_filter,
            'status_filter': status_filter,
            'status_choices': TeacherProfile.Status.choices,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def teacher_create_view(request):
    allowed_departments = get_manageable_departments(request.user, active_only=True)
    if not allowed_departments.exists():
        messages.error(request, 'No active departments are available to add a teacher.')
        return redirect('academics:teacher_list')

    activation_url = None
    created_teacher = None

    if request.method == 'POST':
        form = TeacherCreateForm(request.POST, allowed_departments=allowed_departments)
        if form.is_valid():
            created_teacher = create_teacher_record(
                actor=request.user,
                data=form.cleaned_data,
                request=request,
            )
            if form.cleaned_data['activation_mode'] == 'LINK':
                uidb64 = urlsafe_base64_encode(force_bytes(created_teacher.user.pk))
                token = default_token_generator.make_token(created_teacher.user)
                activation_url = request.build_absolute_uri(
                    reverse('accounts:activate', kwargs={'uidb64': uidb64, 'token': token})
                )
            messages.success(
                request,
                f'Teacher "{created_teacher.user.display_name}" ({created_teacher.employee_id}) added successfully.',
            )
            form = TeacherCreateForm(allowed_departments=allowed_departments)
    else:
        form = TeacherCreateForm(allowed_departments=allowed_departments)

    return render(
        request,
        'academics/teacher_form.html',
        {
            'form': form,
            'page_title': 'Add Teacher',
            'submit_label': 'Add Teacher',
            'is_edit': False,
            'activation_url': activation_url,
            'created_teacher': created_teacher,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def teacher_edit_view(request, pk):
    teacher_profile = get_teacher_for_admin_or_403(request.user, pk)
    allowed_departments = get_manageable_departments(request.user, active_only=True)
    allowed_departments = (
        allowed_departments | Department.objects.filter(pk=teacher_profile.department_id)
    ).distinct()

    if request.method == 'POST':
        form = TeacherEditForm(
            request.POST,
            allowed_departments=allowed_departments,
            teacher_profile=teacher_profile,
        )
        if form.is_valid():
            update_teacher_record(
                actor=request.user,
                teacher_profile=teacher_profile,
                data=form.cleaned_data,
                request=request,
            )
            messages.success(
                request,
                f'Updated teacher "{teacher_profile.user.display_name}" ({teacher_profile.employee_id}).',
            )
            return redirect('academics:teacher_list')
    else:
        form = TeacherEditForm(
            allowed_departments=allowed_departments,
            teacher_profile=teacher_profile,
            initial={
                'employee_id': teacher_profile.employee_id,
                'full_name': teacher_profile.user.full_name,
                'email': teacher_profile.user.email,
                'phone': teacher_profile.user.phone,
                'department': teacher_profile.department,
                'designation': teacher_profile.designation,
                'subject_specialization': teacher_profile.subject_specialization,
                'status': teacher_profile.status,
            },
        )

    return render(
        request,
        'academics/teacher_form.html',
        {
            'form': form,
            'teacher_profile': teacher_profile,
            'page_title': f'Edit Teacher: {teacher_profile.employee_id}',
            'submit_label': 'Save Changes',
            'is_edit': True,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
@require_POST
def teacher_toggle_status_view(request, pk):
    teacher_profile = get_teacher_for_admin_or_403(request.user, pk)
    if teacher_profile.user_id == request.user.pk:
        messages.error(request, 'You cannot deactivate your own account.')
        return redirect('academics:teacher_list')

    activated = toggle_teacher_account_status(
        actor=request.user,
        teacher_profile=teacher_profile,
        request=request,
    )
    if activated:
        messages.success(
            request,
            f'Teacher account "{teacher_profile.employee_id}" has been activated.',
        )
    else:
        messages.warning(
            request,
            f'Teacher account "{teacher_profile.employee_id}" has been deactivated.',
        )
    return redirect('academics:teacher_list')


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def subject_list_view(request):
    search = request.GET.get('q', '').strip()
    dept_filter = request.GET.get('department', '').strip()
    sem_filter = request.GET.get('semester', '').strip()

    department_id = int(dept_filter) if dept_filter.isdigit() else None
    semester_val = int(sem_filter) if sem_filter.isdigit() else None

    subjects = get_scoped_subjects_queryset(
        request.user,
        search=search,
        department_id=department_id,
        semester=semester_val,
    )
    manageable_depts = get_manageable_departments(request.user, active_only=False)

    return render(
        request,
        'academics/subject_list.html',
        {
            'subjects': subjects,
            'manageable_depts': manageable_depts,
            'search': search,
            'dept_filter': dept_filter,
            'sem_filter': sem_filter,
            'semester_choices': Subject.SEMESTER_CHOICES,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def subject_create_view(request):
    allowed_departments = get_manageable_departments(request.user, active_only=True)
    if not allowed_departments.exists():
        messages.error(request, 'No active departments are available to add a subject.')
        return redirect('academics:subject_list')

    if request.method == 'POST':
        form = SubjectForm(request.POST, allowed_departments=allowed_departments)
        if form.is_valid():
            subject = form.save()
            log_security_event(
                actor=request.user,
                action='SUBJECT_CREATED',
                target_model='Subject',
                target_id=subject.pk,
                details={'code': subject.code, 'department': subject.department.code},
                request=request,
            )
            messages.success(request, f'Subject "{subject}" created.')
            return redirect('academics:subject_list')
    else:
        form = SubjectForm(allowed_departments=allowed_departments)

    return render(
        request,
        'academics/subject_form.html',
        {'form': form, 'page_title': 'Add Subject', 'submit_label': 'Add Subject'},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def subject_edit_view(request, pk):
    subject = get_subject_for_admin_or_403(request.user, pk)
    allowed_departments = get_manageable_departments(request.user, active_only=True)
    allowed_departments = (allowed_departments | Department.objects.filter(pk=subject.department_id)).distinct()

    if request.method == 'POST':
        form = SubjectForm(request.POST, instance=subject, allowed_departments=allowed_departments)
        if form.is_valid():
            subject = form.save()
            log_security_event(
                actor=request.user,
                action='SUBJECT_UPDATED',
                target_model='Subject',
                target_id=subject.pk,
                details={'code': subject.code, 'department': subject.department.code},
                request=request,
            )
            messages.success(request, f'Subject "{subject}" updated.')
            return redirect('academics:subject_list')
    else:
        form = SubjectForm(instance=subject, allowed_departments=allowed_departments)

    return render(
        request,
        'academics/subject_form.html',
        {'form': form, 'page_title': f'Edit Subject: {subject.code}', 'submit_label': 'Save Changes'},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def assignment_list_view(request):
    dept_filter = request.GET.get('department', '').strip()
    department_id = int(dept_filter) if dept_filter.isdigit() else None

    assignments = get_scoped_teaching_assignments_queryset(
        request.user,
        department_id=department_id,
    )
    manageable_depts = get_manageable_departments(request.user, active_only=False)

    return render(
        request,
        'academics/assignment_list.html',
        {
            'assignments': assignments,
            'manageable_depts': manageable_depts,
            'dept_filter': dept_filter,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def assignment_create_view(request):
    allowed_departments = get_manageable_departments(request.user, active_only=True)
    if request.method == 'POST':
        form = TeachingAssignmentForm(request.POST, allowed_departments=allowed_departments)
        if form.is_valid():
            ta = TeachingAssignment.objects.create(
                teacher=form.cleaned_data['teacher'],
                subject=form.cleaned_data['subject'],
                class_division=form.cleaned_data['class_division'],
                academic_year=form.cleaned_data['academic_year'],
                is_active=True,
                assigned_by=request.user,
            )
            log_security_event(
                actor=request.user,
                action='TEACHING_ASSIGNMENT_CREATED',
                target_model='TeachingAssignment',
                target_id=ta.pk,
                details={
                    'teacher': ta.teacher.username,
                    'subject': ta.subject.code,
                    'class': str(ta.class_division),
                },
                request=request,
            )
            messages.success(request, f'Teaching assignment created: {ta}.')
            return redirect('academics:assignment_list')
    else:
        form = TeachingAssignmentForm(allowed_departments=allowed_departments)

    return render(
        request,
        'academics/assignment_form.html',
        {'form': form, 'page_title': 'Assign Teacher to Subject & Class'},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
@require_POST
def assignment_toggle_view(request, pk):
    ta = get_teaching_assignment_for_admin_or_403(request.user, pk)
    ta.is_active = not ta.is_active
    ta.save()
    log_security_event(
        actor=request.user,
        action='TEACHING_ASSIGNMENT_TOGGLED',
        target_model='TeachingAssignment',
        target_id=ta.pk,
        details={'is_active': ta.is_active},
        request=request,
    )
    messages.info(request, f'Teaching assignment {"activated" if ta.is_active else "deactivated"}.')
    return redirect('academics:assignment_list')

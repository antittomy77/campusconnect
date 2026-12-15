from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.academics.models import ClassDivision, Subject
from apps.academics.selectors import get_manageable_departments
from apps.accounts.models import RoleAssignment, StudentProfile
from apps.accounts.permissions import role_required
from apps.results.forms import ResultSelectionForm
from apps.results.models import SemesterResult
from apps.results.selectors import (
    get_admin_results_overview,
    get_result_for_audit_or_403,
    get_student_results_summary,
    get_teacher_result_assignments,
    get_teacher_submitted_results,
    verify_teacher_assignment_or_403,
)
from apps.results.services import save_class_semester_results


@role_required(RoleAssignment.Role.TEACHER)
def teacher_results_dashboard_view(request):
    assignments = get_teacher_result_assignments(request.user)
    submitted_results = get_teacher_submitted_results(request.user)[:12]
    return render(
        request,
        'results/teacher_dashboard.html',
        {
            'assignments': assignments,
            'submitted_results': submitted_results,
        },
    )


@role_required(RoleAssignment.Role.TEACHER)
def teacher_enter_results_view(request):
    assignments = get_teacher_result_assignments(request.user)
    if not assignments.exists():
        messages.warning(
            request,
            'You do not have any active teaching assignments yet. Contact your Department Administrator.',
        )
        return redirect('results:teacher_dashboard')

    selected_class = None
    selected_subject = None
    selected_year = None
    selected_semester = None

    if request.method == 'POST':
        try:
            selected_year = int(request.POST.get('academic_year', ''))
            selected_semester = int(request.POST.get('semester', ''))
            class_id = int(request.POST.get('class_division', ''))
            subject_id = int(request.POST.get('subject', ''))
        except (TypeError, ValueError):
            messages.error(request, 'Please select valid Academic Year, Semester, Class, and Subject.')
            return redirect('results:teacher_enter')

        selected_class = get_object_or_404(ClassDivision, pk=class_id)
        selected_subject = get_object_or_404(Subject, pk=subject_id)
        verify_teacher_assignment_or_403(
            request.user,
            class_division=selected_class,
            subject=selected_subject,
            academic_year=selected_year,
        )

        roster = list(
            StudentProfile.objects.filter(
                class_division=selected_class,
                status=StudentProfile.Status.ACTIVE,
            )
            .select_related('user')
            .order_by('register_number')
        )
        student_statuses = {}
        for sp in roster:
            val = request.POST.get(f'student_{sp.pk}')
            if val:
                student_statuses[sp.pk] = val

        # Catch any tampered student_<id> fields outside this class
        for key, val in request.POST.items():
            if key.startswith('student_'):
                raw_id = key.removeprefix('student_')
                if raw_id.isdigit() and int(raw_id) not in student_statuses and val:
                    student_statuses[int(raw_id)] = val

        if not student_statuses:
            messages.error(request, 'Please select PASS or FAIL for at least one student.')
        else:
            reason = request.POST.get('reason', '')
            try:
                _, created_count, updated_count = save_class_semester_results(
                    teacher=request.user,
                    class_division=selected_class,
                    subject=selected_subject,
                    academic_year=selected_year,
                    semester=selected_semester,
                    student_statuses=student_statuses,
                    reason=reason,
                    request=request,
                )
                messages.success(
                    request,
                    f'Saved results for {selected_subject.code} ({selected_class}, Sem {selected_semester}, {selected_year}): '
                    f'{created_count} created, {updated_count} updated.',
                )
                return redirect(
                    f"{reverse('results:teacher_enter')}?academic_year={selected_year}&semester={selected_semester}"
                    f"&class_division={selected_class.pk}&subject={selected_subject.pk}"
                )
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
    else:
        if all(
            request.GET.get(k, '').isdigit()
            for k in ('academic_year', 'semester', 'class_division', 'subject')
        ):
            selected_year = int(request.GET['academic_year'])
            selected_semester = int(request.GET['semester'])
            selected_class = get_object_or_404(ClassDivision, pk=int(request.GET['class_division']))
            selected_subject = get_object_or_404(Subject, pk=int(request.GET['subject']))
            verify_teacher_assignment_or_403(
                request.user,
                class_division=selected_class,
                subject=selected_subject,
                academic_year=selected_year,
            )
        elif assignments.count() == 1:
            ta = assignments.first()
            selected_year = ta.academic_year
            selected_semester = ta.subject.semester
            selected_class = ta.class_division
            selected_subject = ta.subject

    selection_form = ResultSelectionForm(
        initial={
            'academic_year': selected_year,
            'semester': selected_semester,
            'class_division': selected_class,
            'subject': selected_subject,
        },
        assignments_qs=assignments,
    )

    students_with_results = []
    if selected_class and selected_subject and selected_year and selected_semester:
        existing_map = {
            r.student_id: r
            for r in SemesterResult.objects.filter(
                subject=selected_subject,
                semester=selected_semester,
                academic_year=selected_year,
            )
        }
        roster = (
            StudentProfile.objects.filter(
                class_division=selected_class,
                status=StudentProfile.Status.ACTIVE,
            )
            .select_related('user')
            .order_by('register_number')
        )
        for sp in roster:
            existing_res = existing_map.get(sp.pk)
            students_with_results.append(
                {
                    'profile': sp,
                    'existing_result': existing_res,
                    'status': existing_res.status if existing_res else '',
                }
            )

    return render(
        request,
        'results/teacher_enter.html',
        {
            'selection_form': selection_form,
            'selected_class': selected_class,
            'selected_subject': selected_subject,
            'selected_year': selected_year,
            'selected_semester': selected_semester,
            'students_with_results': students_with_results,
        },
    )


@role_required(RoleAssignment.Role.TEACHER)
def teacher_results_history_view(request):
    assignments = get_teacher_result_assignments(request.user)
    class_filter = request.GET.get('class_division', '').strip()
    subject_filter = request.GET.get('subject', '').strip()
    sem_filter = request.GET.get('semester', '').strip()
    year_filter = request.GET.get('academic_year', '').strip()

    results = get_teacher_submitted_results(
        request.user,
        class_division_id=int(class_filter) if class_filter.isdigit() else None,
        subject_id=int(subject_filter) if subject_filter.isdigit() else None,
        semester=int(sem_filter) if sem_filter.isdigit() else None,
        academic_year=int(year_filter) if year_filter.isdigit() else None,
    )

    assigned_classes = ClassDivision.objects.filter(
        pk__in={ta.class_division_id for ta in assignments}
    ).select_related('department')
    assigned_subjects = Subject.objects.filter(
        pk__in={ta.subject_id for ta in assignments}
    ).select_related('department')
    assigned_years = sorted({ta.academic_year for ta in assignments}, reverse=True)

    return render(
        request,
        'results/teacher_history.html',
        {
            'results': results,
            'assigned_classes': assigned_classes,
            'assigned_subjects': assigned_subjects,
            'assigned_years': assigned_years,
            'semester_choices': SemesterResult.SEMESTER_CHOICES,
            'class_filter': class_filter,
            'subject_filter': subject_filter,
            'sem_filter': sem_filter,
            'year_filter': year_filter,
        },
    )


@role_required(RoleAssignment.Role.STUDENT)
def student_results_dashboard_view(request):
    student_profile = (
        StudentProfile.objects.select_related('department', 'class_division', 'user')
        .filter(user=request.user)
        .first()
    )
    year_filter = request.GET.get('academic_year', '').strip()
    sem_filter = request.GET.get('semester', '').strip()

    year_val = int(year_filter) if year_filter.isdigit() else None
    sem_val = int(sem_filter) if sem_filter.isdigit() else None

    summary = get_student_results_summary(
        student_profile,
        academic_year=year_val,
        semester=sem_val,
    )

    return render(
        request,
        'results/student_dashboard.html',
        {
            'student_profile': student_profile,
            'summary': summary,
            'year_filter': year_filter,
            'sem_filter': sem_filter,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def admin_results_dashboard_view(request):
    dept_filter = request.GET.get('department', '').strip()
    class_filter = request.GET.get('class_division', '').strip()
    division_filter = request.GET.get('division', '').strip().upper()
    year_filter = request.GET.get('academic_year', '').strip()
    sem_filter = request.GET.get('semester', '').strip()
    subject_filter = request.GET.get('subject', '').strip()

    overview = get_admin_results_overview(
        request.user,
        department_id=int(dept_filter) if dept_filter.isdigit() else None,
        class_division_id=int(class_filter) if class_filter.isdigit() else None,
        division_name=division_filter,
        academic_year=int(year_filter) if year_filter.isdigit() else None,
        semester=int(sem_filter) if sem_filter.isdigit() else None,
        subject_id=int(subject_filter) if subject_filter.isdigit() else None,
    )
    manageable_depts = get_manageable_departments(request.user, active_only=False)

    return render(
        request,
        'results/admin_dashboard.html',
        {
            'overview': overview,
            'manageable_depts': manageable_depts,
            'semester_choices': SemesterResult.SEMESTER_CHOICES,
            'dept_filter': dept_filter,
            'class_filter': class_filter,
            'division_filter': division_filter,
            'year_filter': year_filter,
            'sem_filter': sem_filter,
            'subject_filter': subject_filter,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN, RoleAssignment.Role.TEACHER)
def result_audit_detail_view(request, pk):
    result = get_result_for_audit_or_403(request.user, pk)
    logs = result.audit_logs.select_related('changed_by').order_by('-changed_at', '-pk')
    return render(
        request,
        'results/result_audit.html',
        {'result': result, 'logs': logs},
    )

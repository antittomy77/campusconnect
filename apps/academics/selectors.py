from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404

from apps.academics.models import ClassDivision, Department, Subject, TeachingAssignment
from apps.accounts.models import RoleAssignment, StudentProfile, TeacherProfile


def get_manageable_departments(user, active_only=True):
    """Return departments the given admin user is authorized to manage."""
    if not user or not user.is_authenticated:
        return Department.objects.none()

    qs = Department.objects.filter(is_active=True) if active_only else Department.objects.all()
    if user.is_main_admin:
        return qs.order_by('code')

    if user.is_dept_admin:
        dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
        return qs.filter(pk__in=dept_ids).order_by('code')

    return Department.objects.none()


def _filter_by_admin_department_scope(user, qs, department_id=None):
    """Scope a department-owned queryset to Main Admin or the Dept Admin's departments."""
    if not user or not user.is_authenticated:
        return qs.none()

    if not user.has_any_role([RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN]):
        return qs.none()

    if user.is_main_admin:
        return qs.filter(department_id=department_id) if department_id else qs

    allowed_dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
    scoped = qs.filter(department_id__in=allowed_dept_ids)
    if department_id:
        if int(department_id) not in allowed_dept_ids:
            return qs.none()
        return scoped.filter(department_id=department_id)
    return scoped


def _assert_admin_department_access(user, department_id, resource_label):
    if user.is_main_admin:
        return
    if user.is_dept_admin:
        allowed_dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
        if department_id in allowed_dept_ids:
            return
    raise PermissionDenied(
        f'You do not have permission to access {resource_label} outside your department.'
    )


def get_scoped_students_queryset(user, *, search='', department_id=None, year=None, status=''):
    """Return StudentProfile queryset strictly scoped to the user's administrative permissions."""
    base_qs = StudentProfile.objects.select_related('user', 'department', 'class_division')
    qs = _filter_by_admin_department_scope(user, base_qs, department_id=department_id)

    if search:
        term = search.strip()
        qs = qs.filter(
            Q(register_number__icontains=term)
            | Q(user__full_name__icontains=term)
            | Q(user__email__icontains=term)
        )

    if year:
        qs = qs.filter(current_year=year)

    if status:
        qs = qs.filter(status=status)

    return qs.order_by('department__code', 'current_year', 'register_number')


def get_student_for_admin_or_403(user, student_pk):
    """Fetch a StudentProfile and enforce department-level isolation."""
    student = get_object_or_404(
        StudentProfile.objects.select_related('user', 'department', 'class_division'),
        pk=student_pk,
    )
    _assert_admin_department_access(user, student.department_id, 'students')
    return student


def get_scoped_teachers_queryset(user, *, search='', department_id=None, status=''):
    """Return TeacherProfile queryset strictly scoped to the user's administrative permissions."""
    base_qs = TeacherProfile.objects.select_related('user', 'department')
    qs = _filter_by_admin_department_scope(user, base_qs, department_id=department_id)

    if search:
        term = search.strip()
        qs = qs.filter(
            Q(user__full_name__icontains=term)
            | Q(user__email__icontains=term)
            | Q(employee_id__icontains=term)
            | Q(subject_specialization__icontains=term)
        )

    if status:
        qs = qs.filter(status=status)

    return qs.order_by('department__code', 'user__full_name', 'employee_id')


def get_teacher_for_admin_or_403(user, teacher_pk):
    """Fetch a TeacherProfile and enforce department-level isolation."""
    teacher = get_object_or_404(
        TeacherProfile.objects.select_related('user', 'department'),
        pk=teacher_pk,
    )
    _assert_admin_department_access(user, teacher.department_id, 'teachers')
    return teacher


def get_scoped_subjects_queryset(user, *, search='', department_id=None, semester=None):
    """Return Subject queryset scoped to the admin's departments."""
    base_qs = Subject.objects.select_related('department')
    qs = _filter_by_admin_department_scope(user, base_qs, department_id=department_id)
    if search:
        term = search.strip()
        qs = qs.filter(Q(code__icontains=term) | Q(name__icontains=term))
    if semester:
        qs = qs.filter(semester=semester)
    return qs.order_by('department__code', 'semester', 'code')


def get_subject_for_admin_or_403(user, subject_pk):
    subject = get_object_or_404(Subject.objects.select_related('department'), pk=subject_pk)
    _assert_admin_department_access(user, subject.department_id, 'subjects')
    return subject


def get_scoped_teaching_assignments_queryset(
    user,
    *,
    department_id=None,
    teacher_id=None,
    class_division_id=None,
):
    """Return TeachingAssignment queryset scoped to Main Admin or Dept Admin's departments."""
    if not user or not user.is_authenticated:
        return TeachingAssignment.objects.none()
    if not user.has_any_role([RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN]):
        return TeachingAssignment.objects.none()

    qs = TeachingAssignment.objects.select_related(
        'teacher', 'subject', 'subject__department', 'class_division', 'class_division__department'
    )
    if user.is_main_admin:
        if department_id:
            qs = qs.filter(subject__department_id=department_id)
    else:
        allowed_dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
        qs = qs.filter(subject__department_id__in=allowed_dept_ids)
        if department_id:
            if int(department_id) not in allowed_dept_ids:
                return TeachingAssignment.objects.none()
            qs = qs.filter(subject__department_id=department_id)

    if teacher_id:
        qs = qs.filter(teacher_id=teacher_id)
    if class_division_id:
        qs = qs.filter(class_division_id=class_division_id)
    return qs.order_by('-academic_year', 'class_division', 'subject__code')


def get_teaching_assignment_for_admin_or_403(user, assignment_pk):
    assignment = get_object_or_404(
        TeachingAssignment.objects.select_related('subject', 'class_division', 'teacher'),
        pk=assignment_pk,
    )
    _assert_admin_department_access(user, assignment.subject.department_id, 'teaching assignments')
    return assignment

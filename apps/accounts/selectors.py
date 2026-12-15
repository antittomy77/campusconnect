from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from apps.accounts.models import RoleAssignment


def get_pending_dept_admin_requests(user):
    if not user or not user.is_main_admin:
        raise PermissionDenied('Only Main Administrator can review Department Admin requests.')
    return (
        RoleAssignment.objects.filter(
            role=RoleAssignment.Role.DEPT_ADMIN,
            status=RoleAssignment.Status.PENDING,
        )
        .select_related('user', 'department')
        .order_by('created_at')
    )


def get_pending_teacher_requests(user):
    if not user or not user.has_any_role([RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN]):
        raise PermissionDenied('Administrative role required to review teacher requests.')

    qs = RoleAssignment.objects.filter(
        role=RoleAssignment.Role.TEACHER,
        status=RoleAssignment.Status.PENDING,
    ).select_related('user', 'user__teacher_profile', 'department')

    if user.is_main_admin:
        return qs.order_by('created_at')

    allowed_dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
    return qs.filter(department_id__in=allowed_dept_ids).order_by('created_at')


def get_teacher_request_for_reviewer_or_403(user, assignment_pk):
    assignment = get_object_or_404(
        RoleAssignment.objects.select_related('user', 'department'),
        pk=assignment_pk,
    )
    if assignment.role != RoleAssignment.Role.TEACHER:
        raise PermissionDenied('Department Administrators can only review Teacher requests.')
    if user.is_main_admin:
        return assignment
    if user.is_dept_admin:
        allowed_dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
        if assignment.department_id in allowed_dept_ids:
            return assignment
    raise PermissionDenied('You cannot review teacher requests outside your department.')

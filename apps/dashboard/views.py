from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.academics.models import Department
from apps.accounts.models import RoleAssignment, SecurityAuditLog
from apps.accounts.permissions import (
    ROLE_DASHBOARD_URL_NAMES,
    get_approved_roles,
    role_required,
)


def home_view(request):
    if not request.user.is_authenticated:
        return redirect('accounts:login')

    if not request.user.can_authenticate_portal():
        logout(request)
        messages.error(request, 'Your account is not active.')
        return redirect('accounts:login')

    roles = get_approved_roles(request.user)
    if not roles:
        return redirect('dashboard:no_role')

    distinct_codes = {ra.role for ra in roles}
    if len(distinct_codes) > 1:
        role_cards = []
        for ra in roles:
            role_cards.append(
                {
                    'assignment': ra,
                    'url_name': ROLE_DASHBOARD_URL_NAMES.get(ra.role, 'dashboard:home'),
                }
            )
        return render(request, 'dashboard/multi_role_hub.html', {'role_cards': role_cards})

    target_url_name = ROLE_DASHBOARD_URL_NAMES.get(roles[0].role, 'dashboard:no_role')
    return redirect(target_url_name)


@login_required
def no_role_view(request):
    return render(request, 'dashboard/no_role.html')


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def main_admin_dashboard(request):
    stats = {
        'total_departments': Department.objects.count(),
        'active_departments': Department.objects.filter(is_active=True).count(),
        'active_dept_admins': RoleAssignment.objects.filter(
            role=RoleAssignment.Role.DEPT_ADMIN,
            status=RoleAssignment.Status.APPROVED,
        ).count(),
        'pending_roles': RoleAssignment.objects.filter(
            status=RoleAssignment.Status.PENDING
        ).count(),
    }
    recent_logs = SecurityAuditLog.objects.select_related('actor')[:8]
    return render(
        request,
        'dashboard/main_admin.html',
        {'stats': stats, 'recent_logs': recent_logs},
    )


@role_required(RoleAssignment.Role.DEPT_ADMIN)
def dept_admin_dashboard(request):
    dept_assignments = (
        request.user.approved_roles()
        .filter(role=RoleAssignment.Role.DEPT_ADMIN)
        .select_related('department')
    )
    return render(
        request,
        'dashboard/dept_admin.html',
        {'dept_assignments': dept_assignments},
    )


@role_required(RoleAssignment.Role.TEACHER)
def teacher_dashboard(request):
    teacher_assignments = (
        request.user.approved_roles()
        .filter(role=RoleAssignment.Role.TEACHER)
        .select_related('department')
    )
    return render(
        request,
        'dashboard/teacher.html',
        {'teacher_assignments': teacher_assignments},
    )


@role_required(RoleAssignment.Role.STUDENT)
def student_dashboard(request):
    student_assignments = (
        request.user.approved_roles()
        .filter(role=RoleAssignment.Role.STUDENT)
        .select_related('department')
    )
    return render(
        request,
        'dashboard/student.html',
        {'student_assignments': student_assignments},
    )

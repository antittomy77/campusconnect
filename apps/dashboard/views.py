from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render

from apps.academics.models import Department
from apps.academics.selectors import (
    get_scoped_students_queryset,
    get_scoped_teachers_queryset,
)
from apps.accounts.models import RoleAssignment, SecurityAuditLog, StudentProfile, TeacherProfile
from apps.accounts.permissions import (
    ROLE_DASHBOARD_URL_NAMES,
    get_approved_roles,
    role_required,
)

STUDENT_MODULES = {
    'attendance': {
        'title': 'Attendance',
        'description': 'View subject-wise conducted sessions and attendance percentage.',
    },
    'results': {
        'title': 'Semester Results',
        'description': 'View semester Pass/Fail results and calculated supply count.',
    },
    'timetable': {
        'title': 'Class Timetable',
        'description': 'View your weekly class schedule and dated timetable exceptions.',
    },
    'events': {
        'title': 'Campus Events',
        'description': 'Browse college/department events, register, or submit proposals.',
    },
    'complaints': {
        'title': 'Complaints',
        'description': 'Submit complaints and track administrator update history.',
    },
    'lost-and-found': {
        'title': 'Lost & Found',
        'description': 'Report lost or found items and browse approved listings.',
    },
}

TEACHER_MODULES = {
    'attendance': {
        'title': 'Attendance',
        'description': 'Mark session attendance for your assigned classes and subjects.',
    },
    'timetable': {
        'title': 'Timetable',
        'description': 'View assigned schedule, make temporary exceptions, or submit permanent changes.',
    },
    'results': {
        'title': 'Semester Results',
        'description': 'Enter Pass/Fail results for assigned classes and subjects.',
    },
    'events': {
        'title': 'Campus Events',
        'description': 'View college and department events.',
    },
    'complaints': {
        'title': 'Complaints',
        'description': 'Review department complaint updates.',
    },
}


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
        'total_students': StudentProfile.objects.count(),
        'total_teachers': TeacherProfile.objects.count(),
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
    dept_students = get_scoped_students_queryset(request.user)
    student_stats = {
        'total': dept_students.count(),
        'active': dept_students.filter(status=StudentProfile.Status.ACTIVE, user__is_active=True).count(),
        'inactive': dept_students.exclude(status=StudentProfile.Status.ACTIVE, user__is_active=True).count(),
    }
    recent_students = dept_students.order_by('-created_at')[:6]
    dept_teachers = get_scoped_teachers_queryset(request.user)
    teacher_stats = {
        'total': dept_teachers.count(),
        'active': dept_teachers.filter(status=TeacherProfile.Status.ACTIVE, user__is_active=True).count(),
        'inactive': dept_teachers.exclude(status=TeacherProfile.Status.ACTIVE, user__is_active=True).count(),
    }
    recent_teachers = dept_teachers.order_by('-created_at')[:5]
    return render(
        request,
        'dashboard/dept_admin.html',
        {
            'dept_assignments': dept_assignments,
            'student_stats': student_stats,
            'recent_students': recent_students,
            'teacher_stats': teacher_stats,
            'recent_teachers': recent_teachers,
        },
    )


@role_required(RoleAssignment.Role.TEACHER)
def teacher_dashboard(request):
    teacher_assignments = (
        request.user.approved_roles()
        .filter(role=RoleAssignment.Role.TEACHER)
        .select_related('department')
    )
    teacher_profile = (
        TeacherProfile.objects.select_related('department', 'user')
        .filter(user=request.user)
        .first()
    )
    return render(
        request,
        'dashboard/teacher.html',
        {
            'teacher_assignments': teacher_assignments,
            'teacher_profile': teacher_profile,
        },
    )


@role_required(RoleAssignment.Role.TEACHER)
def teacher_module_view(request, module_slug):
    module_info = TEACHER_MODULES.get(module_slug)
    if module_info is None:
        raise Http404('Unknown teacher portal module.')
    teacher_profile = (
        TeacherProfile.objects.select_related('department')
        .filter(user=request.user)
        .first()
    )
    return render(
        request,
        'dashboard/teacher_module_pending.html',
        {
            'module_slug': module_slug,
            'module_info': module_info,
            'teacher_profile': teacher_profile,
        },
    )


@role_required(RoleAssignment.Role.STUDENT)
def student_dashboard(request):
    student_assignments = (
        request.user.approved_roles()
        .filter(role=RoleAssignment.Role.STUDENT)
        .select_related('department')
    )
    student_profile = (
        StudentProfile.objects.select_related('department', 'class_division', 'user')
        .filter(user=request.user)
        .first()
    )
    return render(
        request,
        'dashboard/student.html',
        {
            'student_assignments': student_assignments,
            'student_profile': student_profile,
        },
    )


@role_required(RoleAssignment.Role.STUDENT)
def student_module_view(request, module_slug):
    module_info = STUDENT_MODULES.get(module_slug)
    if module_info is None:
        raise Http404('Unknown student portal module.')
    student_profile = (
        StudentProfile.objects.select_related('department', 'class_division')
        .filter(user=request.user)
        .first()
    )
    return render(
        request,
        'dashboard/student_module_pending.html',
        {
            'module_slug': module_slug,
            'module_info': module_info,
            'student_profile': student_profile,
        },
    )

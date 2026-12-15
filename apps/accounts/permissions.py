from functools import wraps

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.accounts.models import RoleAssignment

ROLE_DASHBOARD_URL_NAMES = {
    RoleAssignment.Role.MAIN_ADMIN: 'dashboard:main_admin',
    RoleAssignment.Role.DEPT_ADMIN: 'dashboard:dept_admin',
    RoleAssignment.Role.TEACHER: 'dashboard:teacher',
    RoleAssignment.Role.STUDENT: 'dashboard:student',
}


def get_approved_roles(user):
    if not user or not user.is_authenticated:
        return []
    roles = list(user.approved_roles())
    roles.sort(key=lambda ra: (RoleAssignment.ROLE_PRIORITY.get(ra.role, 99), ra.department.code if ra.department else ''))
    return roles


def get_active_role_assignment(request):
    if not request.user.is_authenticated:
        return None
    roles = get_approved_roles(request.user)
    if not roles:
        return None

    selected_id = request.session.get('active_role_assignment_id')
    if selected_id:
        for role_assignment in roles:
            if role_assignment.pk == selected_id:
                return role_assignment

    default_role = roles[0]
    request.session['active_role_assignment_id'] = default_role.pk
    return default_role


def get_dashboard_url_for_user(user, active_role_assignment=None):
    roles = get_approved_roles(user)
    if not roles:
        return reverse('dashboard:no_role')

    distinct_codes = {ra.role for ra in roles}
    if len(distinct_codes) > 1 and active_role_assignment is None:
        return reverse('dashboard:home')

    target_role = active_role_assignment.role if active_role_assignment else roles[0].role
    url_name = ROLE_DASHBOARD_URL_NAMES.get(target_role, 'dashboard:home')
    return reverse(url_name)


def role_required(*allowed_roles):
    """
    Enforce authentication, active portal account status, and approved role membership.
    Supports users holding multiple approved roles (e.g. DEPT_ADMIN + TEACHER) seamlessly.
    """

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())

            if not request.user.can_authenticate_portal():
                logout(request)
                messages.error(request, 'Your account is not active. Please contact an administrator.')
                return redirect_to_login(request.get_full_path())

            if not request.user.has_any_role(allowed_roles):
                raise PermissionDenied('You do not have permission to access this resource.')

            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator


class RoleRequiredMixin:
    """Class-based view mixin enforcing approved role membership."""

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        if not request.user.can_authenticate_portal():
            logout(request)
            messages.error(request, 'Your account is not active. Please contact an administrator.')
            return redirect_to_login(request.get_full_path())

        if self.allowed_roles and not request.user.has_any_role(self.allowed_roles):
            raise PermissionDenied('You do not have permission to access this resource.')

        return super().dispatch(request, *args, **kwargs)

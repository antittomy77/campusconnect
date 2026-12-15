from apps.accounts.permissions import get_active_role_assignment, get_approved_roles


def role_context(request):
    if not getattr(request, 'user', None) or not request.user.is_authenticated:
        return {
            'user_roles': [],
            'active_role_assignment': None,
            'has_multiple_roles': False,
        }

    roles = get_approved_roles(request.user)
    active_role = get_active_role_assignment(request)
    distinct_role_codes = {r.role for r in roles}
    return {
        'user_roles': roles,
        'active_role_assignment': active_role,
        'has_multiple_roles': len(roles) > 1 or len(distinct_role_codes) > 1,
        'user_role_codes': distinct_role_codes,
    }

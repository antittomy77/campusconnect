from apps.accounts.models import SecurityAuditLog


def get_client_ip(request):
    if request is None:
        return None
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def log_security_event(
    *,
    actor=None,
    action,
    target_model='',
    target_id='',
    details=None,
    request=None,
):
    return SecurityAuditLog.objects.create(
        actor=actor if (actor and getattr(actor, 'is_authenticated', True)) else None,
        action=action,
        target_model=target_model,
        target_id=str(target_id) if target_id else '',
        details=details or {},
        ip_address=get_client_ip(request),
    )

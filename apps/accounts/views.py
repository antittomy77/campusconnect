from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST

from apps.academics.models import Department
from apps.accounts.audit import log_security_event
from apps.accounts.forms import (
    AccountActivationSetPasswordForm,
    AssignStaffRoleForm,
    CampusLoginForm,
    CreateDeptAdminForm,
    DeptAdminAccountRequestForm,
    EditDeptAdminForm,
    StaffRoleRequestForm,
    TeacherAccountRequestForm,
)
from apps.accounts.models import RoleAssignment, SecurityAuditLog
from apps.accounts.permissions import (
    ROLE_DASHBOARD_URL_NAMES,
    get_active_role_assignment,
    get_approved_roles,
    get_dashboard_url_for_user,
    role_required,
)
from apps.accounts.selectors import (
    get_pending_teacher_requests,
    get_teacher_request_for_reviewer_or_403,
)
from apps.accounts.services import (
    approve_role_assignment,
    reject_role_assignment,
    submit_dept_admin_account_request,
    submit_staff_role_request,
    submit_teacher_account_request,
)

User = get_user_model()


def login_view(request):
    if request.user.is_authenticated and request.user.can_authenticate_portal():
        return redirect(get_dashboard_url_for_user(request.user))

    if request.method == 'POST':
        form = CampusLoginForm(request=request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)

            roles = get_approved_roles(user)
            if roles:
                request.session['active_role_assignment_id'] = roles[0].pk

            log_security_event(
                actor=user,
                action='USER_LOGIN_SUCCESS',
                target_model='User',
                target_id=user.pk,
                details={'roles': [f'{r.role}:{r.department.code if r.department else "GLOBAL"}' for r in roles]},
                request=request,
            )

            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                url=next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)

            return redirect(get_dashboard_url_for_user(user))
    else:
        form = CampusLoginForm(request=request)

    return render(
        request,
        'accounts/login.html',
        {'form': form, 'next': request.GET.get('next', '')},
    )


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        log_security_event(
            actor=request.user,
            action='USER_LOGOUT',
            target_model='User',
            target_id=request.user.pk,
            request=request,
        )
    logout(request)
    messages.info(request, 'You have been signed out securely.')
    return redirect('accounts:login')


@login_required
@require_POST
def switch_role_view(request):
    role_id = request.POST.get('role_assignment_id')
    if not role_id:
        messages.error(request, 'Invalid role selection.')
        return redirect('dashboard:home')

    assignment = get_object_or_404(
        RoleAssignment.objects.select_related('department'),
        pk=role_id,
        user=request.user,
        status=RoleAssignment.Status.APPROVED,
    )
    request.session['active_role_assignment_id'] = assignment.pk
    log_security_event(
        actor=request.user,
        action='ROLE_CONTEXT_SWITCHED',
        target_model='RoleAssignment',
        target_id=assignment.pk,
        details={
            'role': assignment.role,
            'department': assignment.department.code if assignment.department else None,
        },
        request=request,
    )
    messages.success(
        request,
        f'Switched active workspace to {assignment.get_role_display()}'
        + (f' ({assignment.department.code})' if assignment.department else '')
        + '.',
    )
    url_name = ROLE_DASHBOARD_URL_NAMES.get(assignment.role, 'dashboard:home')
    return redirect(url_name)


@login_required
def change_password_view(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        for field in form.fields.values():
            field.widget.attrs['class'] = 'form-control'
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            log_security_event(
                actor=user,
                action='PASSWORD_CHANGED',
                target_model='User',
                target_id=user.pk,
                request=request,
            )
            messages.success(request, 'Your password has been updated.')
            return redirect('dashboard:home')
    else:
        form = PasswordChangeForm(request.user)
        for field in form.fields.values():
            field.widget.attrs['class'] = 'form-control'

    return render(request, 'accounts/change_password.html', {'form': form})


def activate_account_view(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is None or not default_token_generator.check_token(user, token):
        messages.error(request, 'This activation link is invalid or has expired.')
        return redirect('accounts:login')

    if request.method == 'POST':
        form = AccountActivationSetPasswordForm(user, request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save(commit=False)
                user.is_active = True
                user.is_activated = True
                user.account_status = User.AccountStatus.ACTIVE
                user.save()

                log_security_event(
                    actor=user,
                    action='ACCOUNT_ACTIVATED',
                    target_model='User',
                    target_id=user.pk,
                    request=request,
                )
            messages.success(request, 'Your account is activated. You can now sign in.')
            return redirect('accounts:login')
    else:
        form = AccountActivationSetPasswordForm(user)

    return render(request, 'accounts/activate_account.html', {'form': form, 'target_user': user})


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def manage_roles_view(request):
    role_filter = request.GET.get('role', '').strip()
    status_filter = request.GET.get('status', '').strip()

    assignments = RoleAssignment.objects.select_related(
        'user', 'department', 'approved_by'
    ).order_by('-created_at')

    if role_filter:
        assignments = assignments.filter(role=role_filter)
    if status_filter:
        assignments = assignments.filter(status=status_filter)

    assign_form = AssignStaffRoleForm()
    return render(
        request,
        'accounts/manage_roles.html',
        {
            'assignments': assignments,
            'assign_form': assign_form,
            'role_filter': role_filter,
            'status_filter': status_filter,
            'role_choices': RoleAssignment.Role.choices,
            'status_choices': RoleAssignment.Status.choices,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def create_dept_admin_view(request):
    activation_url = None
    created_user = None

    if request.method == 'POST':
        form = CreateDeptAdminForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                mode = form.cleaned_data['activation_mode']
                is_immediate = mode == 'PASSWORD'
                user = User.objects.create_user(
                    username=form.cleaned_data['username'],
                    email=form.cleaned_data['email'],
                    full_name=form.cleaned_data['full_name'],
                    phone=form.cleaned_data['phone'],
                    password=form.cleaned_data['password'] if is_immediate else None,
                    is_active=True,
                    is_activated=is_immediate,
                    account_status=(
                        User.AccountStatus.ACTIVE
                        if is_immediate
                        else User.AccountStatus.PENDING
                    ),
                )

                department = form.cleaned_data['department']
                now = timezone.now()

                RoleAssignment.objects.create(
                    user=user,
                    role=RoleAssignment.Role.DEPT_ADMIN,
                    department=department,
                    status=RoleAssignment.Status.APPROVED,
                    approved_by=request.user,
                    approved_at=now,
                )

                assigned_roles = ['DEPT_ADMIN']
                if form.cleaned_data['also_assign_teacher']:
                    RoleAssignment.objects.create(
                        user=user,
                        role=RoleAssignment.Role.TEACHER,
                        department=department,
                        status=RoleAssignment.Status.APPROVED,
                        approved_by=request.user,
                        approved_at=now,
                    )
                    assigned_roles.append('TEACHER')

                log_security_event(
                    actor=request.user,
                    action='DEPT_ADMIN_CREATED',
                    target_model='User',
                    target_id=user.pk,
                    details={
                        'username': user.username,
                        'department': department.code,
                        'roles': assigned_roles,
                        'activation_mode': mode,
                    },
                    request=request,
                )

                created_user = user
                if not is_immediate:
                    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
                    token = default_token_generator.make_token(user)
                    activation_url = request.build_absolute_uri(
                        reverse('accounts:activate', kwargs={'uidb64': uidb64, 'token': token})
                    )

            messages.success(
                request,
                f'Department Administrator "{created_user.display_name}" created for {department.code}.',
            )
            form = CreateDeptAdminForm()
    else:
        form = CreateDeptAdminForm()

    return render(
        request,
        'accounts/create_dept_admin.html',
        {
            'form': form,
            'activation_url': activation_url,
            'created_user': created_user,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
@require_POST
def assign_staff_role_view(request):
    form = AssignStaffRoleForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Please select a valid user, role, and active department.')
        return redirect('accounts:manage_roles')

    target_user = form.cleaned_data['user']
    role = form.cleaned_data['role']
    department = form.cleaned_data['department']

    try:
        with transaction.atomic():
            assignment, created = RoleAssignment.objects.get_or_create(
                user=target_user,
                role=role,
                department=department,
                defaults={
                    'status': RoleAssignment.Status.APPROVED,
                    'approved_by': request.user,
                    'approved_at': timezone.now(),
                },
            )
            if not created:
                if assignment.status == RoleAssignment.Status.APPROVED:
                    messages.info(request, 'This user already holds that approved role in the selected department.')
                    return redirect('accounts:manage_roles')
                assignment.status = RoleAssignment.Status.APPROVED
                assignment.approved_by = request.user
                assignment.approved_at = timezone.now()
                assignment.save()

            log_security_event(
                actor=request.user,
                action='ROLE_ASSIGNED',
                target_model='RoleAssignment',
                target_id=assignment.pk,
                details={
                    'target_user': target_user.username,
                    'role': role,
                    'department': department.code,
                },
                request=request,
            )
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
        return redirect('accounts:manage_roles')

    messages.success(
        request,
        f'Assigned {assignment.get_role_display()} ({department.code}) to {target_user.display_name}.',
    )
    return redirect('accounts:manage_roles')


@role_required(RoleAssignment.Role.MAIN_ADMIN)
@require_POST
def approve_role_view(request, pk):
    assignment = get_object_or_404(RoleAssignment.objects.select_related('user', 'department'), pk=pk)
    try:
        approve_role_assignment(
            reviewer=request.user,
            assignment=assignment,
            review_note=request.POST.get('review_note', ''),
            request=request,
        )
        messages.success(request, f'Approved {assignment}.')
    except ValidationError as exc:
        messages.info(request, '; '.join(exc.messages))
    return redirect('accounts:manage_roles')


@role_required(RoleAssignment.Role.MAIN_ADMIN)
@require_POST
def reject_role_view(request, pk):
    assignment = get_object_or_404(RoleAssignment.objects.select_related('user', 'department'), pk=pk)
    try:
        reject_role_assignment(
            reviewer=request.user,
            assignment=assignment,
            review_note=request.POST.get('review_note', ''),
            request=request,
        )
        messages.warning(request, f'Rejected {assignment}.')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
    return redirect('accounts:manage_roles')


@role_required(RoleAssignment.Role.MAIN_ADMIN)
@require_POST
def revoke_role_view(request, pk):
    assignment = get_object_or_404(RoleAssignment.objects.select_related('user', 'department'), pk=pk)
    if assignment.user == request.user and assignment.role == RoleAssignment.Role.MAIN_ADMIN:
        messages.error(request, 'You cannot revoke your own Main Administrator role.')
        return redirect('accounts:manage_roles')

    with transaction.atomic():
        assignment.status = RoleAssignment.Status.REVOKED
        assignment.save()
        log_security_event(
            actor=request.user,
            action='ROLE_REVOKED',
            target_model='RoleAssignment',
            target_id=assignment.pk,
            details={
                'target_user': assignment.user.username,
                'role': assignment.role,
                'department': assignment.department.code if assignment.department else None,
            },
            request=request,
        )
    messages.warning(request, f'Revoked {assignment}.')
    return redirect('accounts:manage_roles')


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def audit_logs_view(request):
    logs = SecurityAuditLog.objects.select_related('actor')[:100]
    return render(request, 'accounts/audit_logs.html', {'logs': logs})


def register_teacher_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard:home')

    if request.method == 'POST':
        form = TeacherAccountRequestForm(request.POST)
        if form.is_valid():
            assignment = submit_teacher_account_request(data=form.cleaned_data, request=request)
            messages.success(
                request,
                f'Teacher account request submitted for {assignment.department.code}. '
                'You can sign in once your Department Administrator approves it.',
            )
            return redirect('accounts:login')
    else:
        form = TeacherAccountRequestForm()

    return render(request, 'accounts/register_teacher.html', {'form': form})


def register_dept_admin_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard:home')

    if request.method == 'POST':
        form = DeptAdminAccountRequestForm(request.POST)
        if form.is_valid():
            assignment = submit_dept_admin_account_request(data=form.cleaned_data, request=request)
            messages.success(
                request,
                f'Department Administrator request submitted for {assignment.department.code}. '
                'You can sign in once the Main Administrator approves it.',
            )
            return redirect('accounts:login')
    else:
        form = DeptAdminAccountRequestForm()

    return render(request, 'accounts/register_dept_admin.html', {'form': form})


@role_required(RoleAssignment.Role.DEPT_ADMIN, RoleAssignment.Role.TEACHER)
def request_staff_role_view(request):
    if request.method == 'POST':
        form = StaffRoleRequestForm(request.POST)
        if form.is_valid():
            try:
                assignment = submit_staff_role_request(
                    user=request.user,
                    role=form.cleaned_data['role'],
                    department=form.cleaned_data['department'],
                    request=request,
                )
                messages.success(
                    request,
                    f'Submitted request for {assignment.get_role_display()} ({assignment.department.code}).',
                )
                return redirect('accounts:request_staff_role')
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
    else:
        form = StaffRoleRequestForm()

    my_assignments = (
        request.user.role_assignments.select_related('department', 'approved_by')
        .order_by('-created_at')
    )
    return render(
        request,
        'accounts/request_staff_role.html',
        {'form': form, 'my_assignments': my_assignments},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def dept_teacher_requests_view(request):
    pending_requests = get_pending_teacher_requests(request.user)
    return render(
        request,
        'accounts/dept_teacher_requests.html',
        {'pending_requests': pending_requests},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
@require_POST
def dept_approve_teacher_request_view(request, pk):
    assignment = get_teacher_request_for_reviewer_or_403(request.user, pk)
    try:
        approve_role_assignment(
            reviewer=request.user,
            assignment=assignment,
            review_note=request.POST.get('review_note', ''),
            request=request,
        )
        messages.success(
            request,
            f'Approved teacher request for {assignment.user.display_name} ({assignment.department.code}).',
        )
    except ValidationError as exc:
        messages.info(request, '; '.join(exc.messages))
    return redirect('accounts:dept_teacher_requests')


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
@require_POST
def dept_reject_teacher_request_view(request, pk):
    assignment = get_teacher_request_for_reviewer_or_403(request.user, pk)
    try:
        reject_role_assignment(
            reviewer=request.user,
            assignment=assignment,
            review_note=request.POST.get('review_note', ''),
            request=request,
        )
        messages.warning(
            request,
            f'Rejected teacher request for {assignment.user.display_name} ({assignment.department.code}).',
        )
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
    return redirect('accounts:dept_teacher_requests')


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def dept_admin_list_view(request):
    search = request.GET.get('q', '').strip()
    dept_filter = request.GET.get('department', '').strip()
    status_filter = request.GET.get('status', '').strip()

    dept_admins = (
        RoleAssignment.objects.filter(role=RoleAssignment.Role.DEPT_ADMIN)
        .select_related('user', 'department', 'approved_by')
        .order_by('department__code', 'user__full_name')
    )
    if search:
        dept_admins = dept_admins.filter(
            Q(user__username__icontains=search)
            | Q(user__full_name__icontains=search)
            | Q(user__email__icontains=search)
        )
    if dept_filter.isdigit():
        dept_admins = dept_admins.filter(department_id=int(dept_filter))
    if status_filter:
        dept_admins = dept_admins.filter(status=status_filter)

    departments = Department.objects.order_by('code')
    return render(
        request,
        'accounts/dept_admin_list.html',
        {
            'dept_admins': dept_admins,
            'departments': departments,
            'search': search,
            'dept_filter': dept_filter,
            'status_filter': status_filter,
            'status_choices': RoleAssignment.Status.choices,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def edit_dept_admin_view(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    dept_ra = (
        RoleAssignment.objects.filter(user=target_user, role=RoleAssignment.Role.DEPT_ADMIN)
        .select_related('department')
        .order_by('-created_at')
        .first()
    )
    if dept_ra is None:
        messages.error(request, 'Selected user does not have a Department Administrator assignment.')
        return redirect('accounts:dept_admin_list')

    has_teacher_role = RoleAssignment.objects.filter(
        user=target_user,
        role=RoleAssignment.Role.TEACHER,
        status=RoleAssignment.Status.APPROVED,
    ).exists()

    if request.method == 'POST':
        form = EditDeptAdminForm(request.POST, target_user=target_user)
        if form.is_valid():
            with transaction.atomic():
                new_dept = form.cleaned_data['department']
                want_active = form.cleaned_data['is_active']
                want_teacher = form.cleaned_data['also_assign_teacher']

                target_user.username = form.cleaned_data['username']
                target_user.email = form.cleaned_data['email']
                target_user.full_name = form.cleaned_data['full_name']
                target_user.phone = form.cleaned_data['phone']
                target_user.is_active = want_active
                if not want_active:
                    target_user.account_status = User.AccountStatus.SUSPENDED
                else:
                    target_user.account_status = (
                        User.AccountStatus.ACTIVE
                        if target_user.is_activated or target_user.has_usable_password()
                        else User.AccountStatus.PENDING
                    )
                    if target_user.has_usable_password():
                        target_user.is_activated = True
                target_user.save()

                if dept_ra.department_id != new_dept.pk or dept_ra.status != RoleAssignment.Status.APPROVED:
                    dept_ra.department = new_dept
                    dept_ra.status = RoleAssignment.Status.APPROVED
                    dept_ra.approved_by = request.user
                    dept_ra.approved_at = timezone.now()
                    dept_ra.save()

                if want_teacher:
                    t_ra, created = RoleAssignment.objects.get_or_create(
                        user=target_user,
                        role=RoleAssignment.Role.TEACHER,
                        department=new_dept,
                        defaults={
                            'status': RoleAssignment.Status.APPROVED,
                            'approved_by': request.user,
                            'approved_at': timezone.now(),
                        },
                    )
                    if not created and t_ra.status != RoleAssignment.Status.APPROVED:
                        t_ra.status = RoleAssignment.Status.APPROVED
                        t_ra.approved_by = request.user
                        t_ra.approved_at = timezone.now()
                        t_ra.save()
                else:
                    RoleAssignment.objects.filter(
                        user=target_user,
                        role=RoleAssignment.Role.TEACHER,
                        status=RoleAssignment.Status.APPROVED,
                    ).update(status=RoleAssignment.Status.REVOKED)

                log_security_event(
                    actor=request.user,
                    action='DEPT_ADMIN_UPDATED',
                    target_model='User',
                    target_id=target_user.pk,
                    details={
                        'username': target_user.username,
                        'department': new_dept.code,
                        'is_active': target_user.is_active,
                        'also_teacher': want_teacher,
                    },
                    request=request,
                )

            messages.success(request, f'Updated Department Administrator "{target_user.display_name}".')
            return redirect('accounts:dept_admin_list')
    else:
        form = EditDeptAdminForm(
            target_user=target_user,
            initial={
                'username': target_user.username,
                'email': target_user.email,
                'full_name': target_user.full_name,
                'phone': target_user.phone,
                'department': dept_ra.department,
                'also_assign_teacher': has_teacher_role,
                'is_active': target_user.can_authenticate_portal(),
            },
        )

    return render(
        request,
        'accounts/edit_dept_admin.html',
        {'form': form, 'target_user': target_user, 'dept_ra': dept_ra},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
@require_POST
def toggle_dept_admin_status_view(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if target_user.pk == request.user.pk:
        messages.error(request, 'You cannot deactivate your own account.')
        return redirect('accounts:dept_admin_list')

    with transaction.atomic():
        if target_user.is_active and target_user.account_status == User.AccountStatus.ACTIVE:
            target_user.is_active = False
            target_user.account_status = User.AccountStatus.SUSPENDED
            activated = False
        else:
            target_user.is_active = True
            if target_user.has_usable_password():
                target_user.is_activated = True
                target_user.account_status = User.AccountStatus.ACTIVE
            else:
                target_user.account_status = User.AccountStatus.PENDING
            activated = True
        target_user.save()

        log_security_event(
            actor=request.user,
            action='DEPT_ADMIN_STATUS_TOGGLED',
            target_model='User',
            target_id=target_user.pk,
            details={'username': target_user.username, 'activated': activated},
            request=request,
        )

    if activated:
        messages.success(request, f'Department Administrator "{target_user.display_name}" activated.')
    else:
        messages.warning(request, f'Department Administrator "{target_user.display_name}" deactivated.')
    return redirect('accounts:dept_admin_list')

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.audit import log_security_event
from apps.accounts.models import RoleAssignment, TeacherProfile

User = get_user_model()


def _assert_can_review_role(reviewer, assignment):
    if assignment.role in {RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN}:
        if not reviewer.is_main_admin:
            raise PermissionDenied('Only Main Administrator can approve or reject administrative roles.')
        return

    if assignment.role == RoleAssignment.Role.TEACHER:
        if reviewer.is_main_admin:
            return
        if reviewer.is_dept_admin:
            allowed_depts = reviewer.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
            if assignment.department_id in allowed_depts:
                return
        raise PermissionDenied('Only Main Admin or the relevant Department Admin can review teacher requests.')

    if not reviewer.is_main_admin:
        raise PermissionDenied('Unauthorized reviewer.')


@transaction.atomic
def submit_teacher_account_request(*, data, request=None):
    """Create a pending Teacher account, RoleAssignment, and TeacherProfile awaiting Dept Admin approval."""
    emp_id = data['employee_id'].strip().upper()
    department = data['department']

    user = User.objects.create_user(
        username=emp_id,
        email=data['email'],
        full_name=data['full_name'],
        phone=data.get('phone', ''),
        password=data['password'],
        is_active=True,
        is_activated=False,
        account_status=User.AccountStatus.PENDING,
    )

    assignment = RoleAssignment.objects.create(
        user=user,
        role=RoleAssignment.Role.TEACHER,
        department=department,
        status=RoleAssignment.Status.PENDING,
    )

    TeacherProfile.objects.create(
        user=user,
        employee_id=emp_id,
        department=department,
        designation=data['designation'].strip(),
        subject_specialization=data['subject_specialization'].strip(),
        status=TeacherProfile.Status.INACTIVE,
        created_by=None,
    )

    log_security_event(
        actor=user,
        action='TEACHER_ACCOUNT_REQUESTED',
        target_model='RoleAssignment',
        target_id=assignment.pk,
        details={'employee_id': emp_id, 'department': department.code},
        request=request,
    )
    return assignment


@transaction.atomic
def submit_dept_admin_account_request(*, data, request=None):
    """Create a pending Department Admin account and RoleAssignment awaiting Main Admin approval."""
    department = data['department']

    user = User.objects.create_user(
        username=data['username'].strip(),
        email=data['email'],
        full_name=data['full_name'],
        phone=data.get('phone', ''),
        password=data['password'],
        is_active=True,
        is_activated=False,
        account_status=User.AccountStatus.PENDING,
    )

    assignment = RoleAssignment.objects.create(
        user=user,
        role=RoleAssignment.Role.DEPT_ADMIN,
        department=department,
        status=RoleAssignment.Status.PENDING,
    )

    log_security_event(
        actor=user,
        action='DEPT_ADMIN_ACCOUNT_REQUESTED',
        target_model='RoleAssignment',
        target_id=assignment.pk,
        details={'username': user.username, 'department': department.code},
        request=request,
    )
    return assignment


@transaction.atomic
def submit_staff_role_request(*, user, role, department, request=None):
    """Allow an existing non-student user to request an additional Teacher or Dept Admin role."""
    if role not in {RoleAssignment.Role.TEACHER, RoleAssignment.Role.DEPT_ADMIN}:
        raise ValidationError('Only Teacher or Department Administrator roles can be requested.')
    if user.is_student:
        raise PermissionDenied('Student accounts cannot request administrative or teaching roles.')

    existing = RoleAssignment.objects.filter(
        user=user,
        role=role,
        department=department,
    ).first()

    if existing:
        if existing.status in {RoleAssignment.Status.PENDING, RoleAssignment.Status.APPROVED}:
            raise ValidationError(
                'A pending or approved role assignment already exists for this role and department.'
            )
        existing.status = RoleAssignment.Status.PENDING
        existing.approved_by = None
        existing.approved_at = None
        existing.review_note = ''
        existing.save()
        assignment = existing
    else:
        assignment = RoleAssignment.objects.create(
            user=user,
            role=role,
            department=department,
            status=RoleAssignment.Status.PENDING,
        )

    log_security_event(
        actor=user,
        action='STAFF_ROLE_REQUESTED',
        target_model='RoleAssignment',
        target_id=assignment.pk,
        details={'role': role, 'department': department.code},
        request=request,
    )
    return assignment


@transaction.atomic
def approve_role_assignment(*, reviewer, assignment, review_note='', request=None):
    """Approve a pending or revoked role assignment and activate the user/profile if needed."""
    _assert_can_review_role(reviewer, assignment)

    if assignment.status == RoleAssignment.Status.APPROVED:
        raise ValidationError('This role request has already been approved.')

    assignment.status = RoleAssignment.Status.APPROVED
    assignment.approved_by = reviewer
    assignment.approved_at = timezone.now()
    assignment.review_note = review_note.strip()
    assignment.save()

    target_user = assignment.user
    if target_user.has_usable_password():
        target_user.is_active = True
        target_user.is_activated = True
        target_user.account_status = User.AccountStatus.ACTIVE
        target_user.save()

    if assignment.role == RoleAssignment.Role.TEACHER:
        profile = getattr(target_user, 'teacher_profile', None)
        if profile:
            profile.status = TeacherProfile.Status.ACTIVE
            profile.save()

    log_security_event(
        actor=reviewer,
        action='ROLE_APPROVED',
        target_model='RoleAssignment',
        target_id=assignment.pk,
        details={
            'target_user': target_user.username,
            'role': assignment.role,
            'department': assignment.department.code if assignment.department else None,
        },
        request=request,
    )
    return assignment


@transaction.atomic
def reject_role_assignment(*, reviewer, assignment, review_note='', request=None):
    """Reject a pending role assignment and record reviewer, date, and note."""
    _assert_can_review_role(reviewer, assignment)

    if assignment.status != RoleAssignment.Status.PENDING:
        raise ValidationError('Only pending requests can be rejected.')

    assignment.status = RoleAssignment.Status.REJECTED
    assignment.approved_by = reviewer
    assignment.approved_at = timezone.now()
    assignment.review_note = review_note.strip()
    assignment.save()

    target_user = assignment.user
    if not target_user.approved_roles().exists():
        target_user.account_status = User.AccountStatus.REJECTED
        target_user.save()

    if assignment.role == RoleAssignment.Role.TEACHER:
        profile = getattr(target_user, 'teacher_profile', None)
        if profile and not target_user.has_role(RoleAssignment.Role.TEACHER):
            profile.status = TeacherProfile.Status.INACTIVE
            profile.save()

    log_security_event(
        actor=reviewer,
        action='ROLE_REJECTED',
        target_model='RoleAssignment',
        target_id=assignment.pk,
        details={
            'target_user': target_user.username,
            'role': assignment.role,
            'department': assignment.department.code if assignment.department else None,
            'review_note': assignment.review_note,
        },
        request=request,
    )
    return assignment

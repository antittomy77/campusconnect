from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.academics.models import ClassDivision
from apps.accounts.audit import log_security_event
from apps.accounts.models import RoleAssignment, StudentProfile, TeacherProfile

User = get_user_model()


def resolve_class_division(*, department, year_of_study, semester, division_name):
    """Get or create a ClassDivision for the current academic year."""
    academic_year = timezone.now().year
    division, created = ClassDivision.objects.get_or_create(
        department=department,
        academic_year=academic_year,
        year_of_study=year_of_study,
        division_name=division_name.strip().upper(),
        defaults={'semester': semester, 'is_active': True},
    )
    if not created and division.semester != semester:
        division.semester = semester
        division.save()
    return division


@transaction.atomic
def create_student_record(*, actor, data, request=None):
    """Create User, approved STUDENT RoleAssignment, ClassDivision, and StudentProfile."""
    is_immediate = data['activation_mode'] == 'PASSWORD'
    reg_num = data['register_number'].strip().upper()
    department = data['department']

    user = User.objects.create_user(
        username=reg_num,
        email=data['email'],
        full_name=data['full_name'],
        phone=data.get('phone', ''),
        password=data['password'] if is_immediate else None,
        is_active=True,
        is_activated=is_immediate,
        account_status=(
            User.AccountStatus.ACTIVE if is_immediate else User.AccountStatus.PENDING
        ),
    )

    RoleAssignment.objects.create(
        user=user,
        role=RoleAssignment.Role.STUDENT,
        department=department,
        status=RoleAssignment.Status.APPROVED,
        approved_by=actor,
        approved_at=timezone.now(),
    )

    class_division = resolve_class_division(
        department=department,
        year_of_study=data['current_year'],
        semester=data['semester'],
        division_name=data['division_name'],
    )

    student_profile = StudentProfile.objects.create(
        user=user,
        register_number=reg_num,
        department=department,
        admission_year=data['admission_year'],
        current_year=data['current_year'],
        semester=data['semester'],
        class_division=class_division,
        status=StudentProfile.Status.ACTIVE,
        created_by=actor,
    )

    log_security_event(
        actor=actor,
        action='STUDENT_CREATED',
        target_model='StudentProfile',
        target_id=student_profile.pk,
        details={
            'register_number': student_profile.register_number,
            'department': department.code,
            'year': student_profile.current_year,
            'semester': student_profile.semester,
            'division': class_division.division_name,
            'activation_mode': data['activation_mode'],
        },
        request=request,
    )
    return student_profile


@transaction.atomic
def update_student_record(*, actor, student_profile, data, request=None):
    """Update student account, academic enrollment, and department role scope."""
    user = student_profile.user
    reg_num = data['register_number'].strip().upper()
    department = data['department']
    new_status = data['status']

    user.username = reg_num
    user.full_name = data['full_name']
    user.email = data['email']
    user.phone = data.get('phone', '')

    if new_status == StudentProfile.Status.INACTIVE:
        user.is_active = False
        user.account_status = User.AccountStatus.SUSPENDED
    else:
        user.is_active = True
        if user.is_activated:
            user.account_status = User.AccountStatus.ACTIVE
        else:
            user.account_status = User.AccountStatus.PENDING
    user.save()

    class_division = resolve_class_division(
        department=department,
        year_of_study=data['current_year'],
        semester=data['semester'],
        division_name=data['division_name'],
    )

    if student_profile.department_id != department.pk:
        role_assignment = RoleAssignment.objects.filter(
            user=user,
            role=RoleAssignment.Role.STUDENT,
        ).first()
        if role_assignment:
            role_assignment.department = department
            role_assignment.save()

    student_profile.register_number = reg_num
    student_profile.department = department
    student_profile.admission_year = data['admission_year']
    student_profile.current_year = data['current_year']
    student_profile.semester = data['semester']
    student_profile.class_division = class_division
    student_profile.status = new_status
    student_profile.save()

    log_security_event(
        actor=actor,
        action='STUDENT_UPDATED',
        target_model='StudentProfile',
        target_id=student_profile.pk,
        details={
            'register_number': student_profile.register_number,
            'department': department.code,
            'year': student_profile.current_year,
            'semester': student_profile.semester,
            'division': class_division.division_name,
            'status': student_profile.status,
        },
        request=request,
    )
    return student_profile


@transaction.atomic
def toggle_student_account_status(*, actor, student_profile, request=None):
    """Toggle a student's active/deactivated account state."""
    user = student_profile.user
    currently_active = user.is_active and student_profile.status == StudentProfile.Status.ACTIVE

    if currently_active:
        user.is_active = False
        user.account_status = User.AccountStatus.SUSPENDED
        student_profile.status = StudentProfile.Status.INACTIVE
        activated = False
    else:
        user.is_active = True
        if user.has_usable_password():
            user.is_activated = True
            user.account_status = User.AccountStatus.ACTIVE
        else:
            user.account_status = User.AccountStatus.PENDING
        student_profile.status = StudentProfile.Status.ACTIVE
        activated = True

    user.save()
    student_profile.save()

    log_security_event(
        actor=actor,
        action='STUDENT_STATUS_TOGGLED',
        target_model='StudentProfile',
        target_id=student_profile.pk,
        details={
            'register_number': student_profile.register_number,
            'department': student_profile.department.code,
            'activated': activated,
        },
        request=request,
    )
    return activated


@transaction.atomic
def create_teacher_record(*, actor, data, request=None):
    """Create User, approved TEACHER RoleAssignment, and TeacherProfile."""
    is_immediate = data['activation_mode'] == 'PASSWORD'
    emp_id = data['employee_id'].strip().upper()
    department = data['department']

    user = User.objects.create_user(
        username=emp_id,
        email=data['email'],
        full_name=data['full_name'],
        phone=data.get('phone', ''),
        password=data['password'] if is_immediate else None,
        is_active=True,
        is_activated=is_immediate,
        account_status=(
            User.AccountStatus.ACTIVE if is_immediate else User.AccountStatus.PENDING
        ),
    )

    RoleAssignment.objects.create(
        user=user,
        role=RoleAssignment.Role.TEACHER,
        department=department,
        status=RoleAssignment.Status.APPROVED,
        approved_by=actor,
        approved_at=timezone.now(),
    )

    teacher_profile = TeacherProfile.objects.create(
        user=user,
        employee_id=emp_id,
        department=department,
        designation=data['designation'].strip(),
        subject_specialization=data['subject_specialization'].strip(),
        status=TeacherProfile.Status.ACTIVE,
        created_by=actor,
    )

    log_security_event(
        actor=actor,
        action='TEACHER_CREATED',
        target_model='TeacherProfile',
        target_id=teacher_profile.pk,
        details={
            'employee_id': teacher_profile.employee_id,
            'department': department.code,
            'designation': teacher_profile.designation,
            'activation_mode': data['activation_mode'],
        },
        request=request,
    )
    return teacher_profile


@transaction.atomic
def update_teacher_record(*, actor, teacher_profile, data, request=None):
    """Update teacher account, profile details, and TEACHER role department scope."""
    user = teacher_profile.user
    emp_id = data['employee_id'].strip().upper()
    department = data['department']
    new_status = data['status']

    user.username = emp_id
    user.full_name = data['full_name']
    user.email = data['email']
    user.phone = data.get('phone', '')

    if new_status == TeacherProfile.Status.INACTIVE:
        user.is_active = False
        user.account_status = User.AccountStatus.SUSPENDED
    else:
        user.is_active = True
        user.account_status = (
            User.AccountStatus.ACTIVE if user.is_activated else User.AccountStatus.PENDING
        )
    user.save()

    if teacher_profile.department_id != department.pk:
        role_assignment = RoleAssignment.objects.filter(
            user=user,
            role=RoleAssignment.Role.TEACHER,
        ).first()
        if role_assignment:
            role_assignment.department = department
            role_assignment.save()

    teacher_profile.employee_id = emp_id
    teacher_profile.department = department
    teacher_profile.designation = data['designation'].strip()
    teacher_profile.subject_specialization = data['subject_specialization'].strip()
    teacher_profile.status = new_status
    teacher_profile.save()

    log_security_event(
        actor=actor,
        action='TEACHER_UPDATED',
        target_model='TeacherProfile',
        target_id=teacher_profile.pk,
        details={
            'employee_id': teacher_profile.employee_id,
            'department': department.code,
            'designation': teacher_profile.designation,
            'status': teacher_profile.status,
        },
        request=request,
    )
    return teacher_profile


@transaction.atomic
def toggle_teacher_account_status(*, actor, teacher_profile, request=None):
    """Toggle a teacher's active/deactivated account state."""
    user = teacher_profile.user
    currently_active = user.is_active and teacher_profile.status == TeacherProfile.Status.ACTIVE

    if currently_active:
        user.is_active = False
        user.account_status = User.AccountStatus.SUSPENDED
        teacher_profile.status = TeacherProfile.Status.INACTIVE
        activated = False
    else:
        user.is_active = True
        if user.has_usable_password():
            user.is_activated = True
            user.account_status = User.AccountStatus.ACTIVE
        else:
            user.account_status = User.AccountStatus.PENDING
        teacher_profile.status = TeacherProfile.Status.ACTIVE
        activated = True

    user.save()
    teacher_profile.save()

    log_security_event(
        actor=actor,
        action='TEACHER_STATUS_TOGGLED',
        target_model='TeacherProfile',
        target_id=teacher_profile.pk,
        details={
            'employee_id': teacher_profile.employee_id,
            'department': teacher_profile.department.code,
            'activated': activated,
        },
        request=request,
    )
    return activated

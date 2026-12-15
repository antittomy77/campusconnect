from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class UserManager(BaseUserManager):
    """Custom manager for CampusConnect User."""

    use_in_migrations = True

    def _create_user(self, username, email, password, **extra_fields):
        if not username:
            raise ValueError('Username must be set.')
        if not email:
            raise ValueError('Email address must be set.')

        email = self.normalize_email(email).lower()
        username = username.strip()
        user = self.model(username=username, email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, username, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(username, email, password, **extra_fields)

    def create_superuser(self, username, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('is_activated', True)
        extra_fields.setdefault('account_status', User.AccountStatus.ACTIVE)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')
        if not password:
            raise ValueError('Superuser must have a password.')

        return self._create_user(username, email, password, **extra_fields)


class User(AbstractUser):
    """Custom CampusConnect user supporting multiple scoped role assignments."""

    class AccountStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pending Activation/Approval'
        ACTIVE = 'ACTIVE', 'Active'
        SUSPENDED = 'SUSPENDED', 'Suspended'
        REJECTED = 'REJECTED', 'Rejected'

    full_name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    account_status = models.CharField(
        max_length=20,
        choices=AccountStatus.choices,
        default=AccountStatus.PENDING,
    )
    is_activated = models.BooleanField(default=False)

    objects = UserManager()

    REQUIRED_FIELDS = ['email', 'full_name']

    class Meta:
        ordering = ['full_name', 'username']

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        if self.username:
            self.username = self.username.strip()
        if self.full_name:
            self.full_name = self.full_name.strip()
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        return self.full_name or self.get_full_name() or self.username

    def can_authenticate_portal(self):
        return (
            self.is_active
            and self.is_activated
            and self.account_status == self.AccountStatus.ACTIVE
        )

    def approved_roles(self):
        return self.role_assignments.filter(
            status=RoleAssignment.Status.APPROVED
        ).select_related('department')

    def has_role(self, role, department=None):
        qs = self.approved_roles().filter(role=role)
        if department is not None:
            dept_id = department.pk if hasattr(department, 'pk') else department
            qs = qs.filter(department_id=dept_id)
        return qs.exists()

    def has_any_role(self, roles):
        return self.approved_roles().filter(role__in=roles).exists()

    def get_role_codes(self):
        return list(
            self.approved_roles()
            .values_list('role', flat=True)
            .distinct()
        )

    def get_department_ids_for_role(self, role):
        return list(
            self.approved_roles()
            .filter(role=role, department__isnull=False)
            .values_list('department_id', flat=True)
        )

    @property
    def is_main_admin(self):
        return self.has_role(RoleAssignment.Role.MAIN_ADMIN)

    @property
    def is_dept_admin(self):
        return self.has_role(RoleAssignment.Role.DEPT_ADMIN)

    @property
    def is_teacher(self):
        return self.has_role(RoleAssignment.Role.TEACHER)

    @property
    def is_student(self):
        return self.has_role(RoleAssignment.Role.STUDENT)

    def __str__(self):
        return f'{self.display_name} ({self.username})'


class RoleAssignment(models.Model):
    """Scoped role assignment allowing one user to hold multiple roles (e.g. Dept Admin + Teacher)."""

    class Role(models.TextChoices):
        MAIN_ADMIN = 'MAIN_ADMIN', 'Main Administrator'
        DEPT_ADMIN = 'DEPT_ADMIN', 'Department Administrator'
        TEACHER = 'TEACHER', 'Teacher'
        STUDENT = 'STUDENT', 'Student'

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending Approval'
        APPROVED = 'APPROVED', 'Approved'
        REVOKED = 'REVOKED', 'Revoked'
        REJECTED = 'REJECTED', 'Rejected'

    ROLE_PRIORITY = {
        Role.MAIN_ADMIN: 1,
        Role.DEPT_ADMIN: 2,
        Role.TEACHER: 3,
        Role.STUDENT: 4,
    }

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='role_assignments',
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    department = models.ForeignKey(
        'academics.Department',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='role_assignments',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_role_assignments',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['user__full_name', 'role']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'role', 'department'],
                name='unique_user_role_department',
            ),
            models.UniqueConstraint(
                fields=['user', 'role'],
                condition=Q(department__isnull=True),
                name='unique_user_global_role',
            ),
        ]

    def clean(self):
        if self.role == self.Role.MAIN_ADMIN and self.department is not None:
            raise ValidationError('Main Administrator role cannot be scoped to a department.')
        if self.role != self.Role.MAIN_ADMIN and self.department is None:
            raise ValidationError(f'{self.get_role_display()} role must belong to a department.')

        if self.user_id:
            existing_roles = set(
                RoleAssignment.objects.filter(
                    user_id=self.user_id,
                    status__in=[self.Status.PENDING, self.Status.APPROVED],
                )
                .exclude(pk=self.pk)
                .values_list('role', flat=True)
            )
            if self.role == self.Role.STUDENT and existing_roles - {self.Role.STUDENT}:
                raise ValidationError('A student account cannot hold administrative or teaching roles.')
            if self.role != self.Role.STUDENT and self.Role.STUDENT in existing_roles:
                raise ValidationError('Staff/admin roles cannot be assigned to a student account.')

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        dept = f' ({self.department.code})' if self.department else ''
        return f'{self.user.username} -> {self.get_role_display()}{dept} [{self.status}]'


class SecurityAuditLog(models.Model):
    """Immutable audit log for security-sensitive actions."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='security_audit_logs',
    )
    action = models.CharField(max_length=100)
    target_model = models.CharField(max_length=80, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        actor_name = self.actor.username if self.actor else 'SYSTEM'
        return f'[{self.created_at:%Y-%m-%d %H:%M}] {actor_name}: {self.action}'


class StudentProfile(models.Model):
    """Academic and enrollment profile for a student account."""

    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        INACTIVE = 'INACTIVE', 'Inactive'
        GRADUATED = 'GRADUATED', 'Graduated'

    YEAR_CHOICES = [
        (1, '1st Year'),
        (2, '2nd Year'),
        (3, '3rd Year'),
        (4, '4th Year'),
    ]
    SEMESTER_CHOICES = [(i, f'Semester {i}') for i in range(1, 9)]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='student_profile',
    )
    register_number = models.CharField(max_length=30, unique=True)
    department = models.ForeignKey(
        'academics.Department',
        on_delete=models.PROTECT,
        related_name='students',
    )
    admission_year = models.PositiveIntegerField()
    current_year = models.PositiveSmallIntegerField(choices=YEAR_CHOICES)
    semester = models.PositiveSmallIntegerField(choices=SEMESTER_CHOICES)
    class_division = models.ForeignKey(
        'academics.ClassDivision',
        on_delete=models.PROTECT,
        related_name='students',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_students',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['department__code', 'current_year', 'register_number']

    def clean(self):
        if self.register_number:
            self.register_number = self.register_number.strip().upper()

        if self.admission_year and (self.admission_year < 2000 or self.admission_year > 2100):
            raise ValidationError('Admission year must be between 2000 and 2100.')

        if self.current_year and self.semester:
            valid_semesters = {2 * self.current_year - 1, 2 * self.current_year}
            if self.semester not in valid_semesters:
                raise ValidationError(
                    f'Semester {self.semester} does not match Year {self.current_year} '
                    f'(expected {2 * self.current_year - 1} or {2 * self.current_year}).'
                )

        if self.class_division_id and self.department_id:
            if self.class_division.department_id != self.department_id:
                raise ValidationError('Selected class/division does not belong to the student department.')

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def is_account_active(self):
        return self.user.can_authenticate_portal() and self.status == self.Status.ACTIVE

    def __str__(self):
        return f'{self.register_number} - {self.user.display_name}'


class TeacherProfile(models.Model):
    """Academic profile for a teacher account."""

    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        INACTIVE = 'INACTIVE', 'Inactive'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='teacher_profile',
    )
    employee_id = models.CharField(max_length=30, unique=True)
    department = models.ForeignKey(
        'academics.Department',
        on_delete=models.PROTECT,
        related_name='teachers',
    )
    designation = models.CharField(max_length=100)
    subject_specialization = models.CharField(max_length=200)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_teachers',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['department__code', 'user__full_name', 'employee_id']

    def clean(self):
        if self.employee_id:
            self.employee_id = self.employee_id.strip().upper()
        if self.designation:
            self.designation = self.designation.strip()
        if self.subject_specialization:
            self.subject_specialization = self.subject_specialization.strip()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def is_account_active(self):
        return self.user.can_authenticate_portal() and self.status == self.Status.ACTIVE

    def __str__(self):
        return f'{self.employee_id} - {self.user.display_name}'

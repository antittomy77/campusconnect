from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Department(models.Model):
    """Academic department within the college."""

    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_departments',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def clean(self):
        if self.name:
            self.name = self.name.strip()
        if self.code:
            self.code = self.code.strip().upper()

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.code} - {self.name}'


class ClassDivision(models.Model):
    """Class/Division grouping within a department, year, semester, and academic year."""

    YEAR_CHOICES = [
        (1, '1st Year'),
        (2, '2nd Year'),
        (3, '3rd Year'),
        (4, '4th Year'),
    ]
    SEMESTER_CHOICES = [(i, f'Semester {i}') for i in range(1, 9)]

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='class_divisions',
    )
    academic_year = models.PositiveIntegerField()
    year_of_study = models.PositiveSmallIntegerField(choices=YEAR_CHOICES)
    semester = models.PositiveSmallIntegerField(choices=SEMESTER_CHOICES)
    division_name = models.CharField(max_length=10)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['department__code', 'year_of_study', 'division_name', '-academic_year']
        constraints = [
            models.UniqueConstraint(
                fields=['department', 'academic_year', 'year_of_study', 'division_name'],
                name='unique_class_division',
            ),
        ]

    def clean(self):
        if self.division_name:
            self.division_name = self.division_name.strip().upper()
        if self.year_of_study and self.semester:
            valid_semesters = {2 * self.year_of_study - 1, 2 * self.year_of_study}
            if self.semester not in valid_semesters:
                raise ValidationError(
                    f'Semester {self.semester} is invalid for Year {self.year_of_study}. '
                    f'Expected semester {2 * self.year_of_study - 1} or {2 * self.year_of_study}.'
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.department.code} Y{self.year_of_study}-{self.division_name} (Sem {self.semester}, {self.academic_year})'


class Subject(models.Model):
    """Academic subject belonging to a department and semester."""

    SEMESTER_CHOICES = [(i, f'Semester {i}') for i in range(1, 9)]

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='subjects',
    )
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    semester = models.PositiveSmallIntegerField(choices=SEMESTER_CHOICES)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['department__code', 'semester', 'code']

    def clean(self):
        if self.code:
            self.code = self.code.strip().upper()
        if self.name:
            self.name = self.name.strip()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.code} - {self.name}'


class TeachingAssignment(models.Model):
    """Links a teacher to a subject and ClassDivision for an academic year."""

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='teaching_assignments',
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='teaching_assignments',
    )
    class_division = models.ForeignKey(
        ClassDivision,
        on_delete=models.PROTECT,
        related_name='teaching_assignments',
    )
    academic_year = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_teaching_assignments',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-academic_year', 'class_division', 'subject__code']
        constraints = [
            models.UniqueConstraint(
                fields=['teacher', 'subject', 'class_division', 'academic_year'],
                name='unique_teaching_assignment',
            ),
        ]

    def clean(self):
        from apps.accounts.models import RoleAssignment

        if self.teacher_id and not self.teacher.has_role(RoleAssignment.Role.TEACHER):
            raise ValidationError('Assigned user must hold an approved Teacher role.')
        if self.subject_id and self.class_division_id:
            if self.subject.department_id != self.class_division.department_id:
                raise ValidationError(
                    'Subject and Class/Division must belong to the same department.'
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f'{self.teacher.display_name} -> {self.subject.code} '
            f'({self.class_division.department.code} Y{self.class_division.year_of_study}-{self.class_division.division_name}, {self.academic_year})'
        )

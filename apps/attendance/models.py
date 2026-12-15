from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.academics.models import ClassDivision, Subject, TeachingAssignment
from apps.accounts.models import StudentProfile


class AttendanceSession(models.Model):
    """Represents a single scheduled class session for attendance tracking."""

    class Status(models.TextChoices):
        CONDUCTED = 'CONDUCTED', 'Conducted'
        CANCELLED = 'CANCELLED', 'Cancelled'

    teaching_assignment = models.ForeignKey(
        TeachingAssignment,
        on_delete=models.PROTECT,
        related_name='attendance_sessions',
        null=True,
        blank=True,
    )
    class_division = models.ForeignKey(
        ClassDivision,
        on_delete=models.PROTECT,
        related_name='attendance_sessions',
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='attendance_sessions',
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='taught_attendance_sessions',
    )
    date = models.DateField()
    session_number = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CONDUCTED,
    )
    is_scheduled = models.BooleanField(default=True)
    remarks = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-session_number', 'class_division']
        constraints = [
            models.UniqueConstraint(
                fields=['class_division', 'subject', 'date', 'session_number'],
                name='unique_attendance_session',
            ),
        ]

    def clean(self):
        if self.session_number is not None and self.session_number < 1:
            raise ValidationError('Session number must be at least 1.')

        if self.subject_id and self.class_division_id:
            if self.subject.department_id != self.class_division.department_id:
                raise ValidationError('Subject and class/division must belong to the same department.')

        if self.teaching_assignment_id:
            ta = self.teaching_assignment
            if not ta.is_active:
                raise ValidationError('Selected teaching assignment is inactive.')
            if (
                ta.teacher_id != self.teacher_id
                or ta.subject_id != self.subject_id
                or ta.class_division_id != self.class_division_id
            ):
                raise ValidationError(
                    'Session teacher, subject, and class/division must match the teaching assignment.'
                )
        elif self.teacher_id and self.subject_id and self.class_division_id:
            has_assignment = TeachingAssignment.objects.filter(
                teacher_id=self.teacher_id,
                subject_id=self.subject_id,
                class_division_id=self.class_division_id,
                is_active=True,
            ).exists()
            if not has_assignment:
                raise ValidationError(
                    'Teacher is not actively assigned to teach this subject for the selected class.'
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def counts_toward_percentage(self):
        return self.status == self.Status.CONDUCTED and self.is_scheduled

    def __str__(self):
        return f'{self.date} S{self.session_number} - {self.class_division} - {self.subject.code} ({self.status})'


class AttendanceRecord(models.Model):
    """Per-student attendance status for a specific AttendanceSession."""

    class Status(models.TextChoices):
        PRESENT = 'PRESENT', 'Present'
        ABSENT = 'ABSENT', 'Absent'

    session = models.ForeignKey(
        AttendanceSession,
        on_delete=models.CASCADE,
        related_name='records',
    )
    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.PROTECT,
        related_name='attendance_records',
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PRESENT,
    )
    marked_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['student__register_number']
        constraints = [
            models.UniqueConstraint(
                fields=['session', 'student'],
                name='unique_session_student_attendance',
            ),
        ]

    def clean(self):
        if self.session_id and self.student_id:
            if self.student.class_division_id != self.session.class_division_id:
                raise ValidationError(
                    f'Student {self.student.register_number} does not belong to {self.session.class_division}.'
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.student.register_number} -> {self.status} ({self.session.date} S{self.session.session_number})'

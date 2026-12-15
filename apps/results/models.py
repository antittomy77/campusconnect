from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.academics.models import ClassDivision, Subject
from apps.accounts.models import StudentProfile


class SemesterResult(models.Model):
    """Pass/Fail semester result for a student in a subject, semester, and academic year."""

    class Status(models.TextChoices):
        PASS = 'PASS', 'Pass'
        FAIL = 'FAIL', 'Fail'

    SEMESTER_CHOICES = [(i, f'Semester {i}') for i in range(1, 9)]

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.PROTECT,
        related_name='semester_results',
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='semester_results',
    )
    class_division = models.ForeignKey(
        ClassDivision,
        on_delete=models.PROTECT,
        related_name='semester_results',
    )
    semester = models.PositiveSmallIntegerField(choices=SEMESTER_CHOICES)
    academic_year = models.PositiveIntegerField()
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
    )
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='entered_results',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-academic_year', '-semester', 'student__register_number', 'subject__code']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'subject', 'semester', 'academic_year'],
                name='unique_semester_result_per_year',
            ),
        ]

    def clean(self):
        if self.semester is not None and not (1 <= self.semester <= 8):
            raise ValidationError('Semester must be between 1 and 8.')
        if self.academic_year is not None and not (2000 <= self.academic_year <= 2100):
            raise ValidationError('Academic year must be between 2000 and 2100.')
        if self.student_id and self.subject_id:
            if self.student.department_id != self.subject.department_id:
                raise ValidationError('Student and subject must belong to the same department.')
        if self.class_division_id and self.subject_id:
            if self.class_division.department_id != self.subject.department_id:
                raise ValidationError('Class/division and subject must belong to the same department.')

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f'{self.student.register_number} | {self.subject.code} | '
            f'Sem {self.semester} ({self.academic_year}) -> {self.status}'
        )


class ResultAuditLog(models.Model):
    """Immutable audit trail recording every result entry and Pass/Fail update."""

    result = models.ForeignKey(
        SemesterResult,
        on_delete=models.CASCADE,
        related_name='audit_logs',
    )
    previous_status = models.CharField(
        max_length=10,
        choices=SemesterResult.Status.choices,
        null=True,
        blank=True,
    )
    new_status = models.CharField(
        max_length=10,
        choices=SemesterResult.Status.choices,
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='result_audit_logs',
    )
    reason = models.CharField(max_length=255, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-changed_at', '-pk']

    def __str__(self):
        prev = self.previous_status or 'NEW'
        return f'{self.result.student.register_number} ({self.result.subject.code}): {prev} -> {self.new_status}'

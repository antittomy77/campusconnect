from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.audit import log_security_event
from apps.accounts.models import StudentProfile
from apps.results.models import ResultAuditLog, SemesterResult
from apps.results.selectors import verify_teacher_assignment_or_403


@transaction.atomic
def save_class_semester_results(
    *,
    teacher,
    class_division,
    subject,
    academic_year,
    semester,
    student_statuses,
    reason='',
    request=None,
):
    """
    Create or update Pass/Fail SemesterResult entries for an assigned class and subject.
    Prevents duplicate records and writes ResultAuditLog entries for every creation or status change.
    """
    verify_teacher_assignment_or_403(
        teacher,
        class_division=class_division,
        subject=subject,
        academic_year=academic_year,
    )

    if not (1 <= semester <= 8):
        raise ValidationError('Semester must be between 1 and 8.')

    valid_students = {
        sp.pk: sp
        for sp in StudentProfile.objects.filter(
            class_division=class_division,
            status=StudentProfile.Status.ACTIVE,
        ).select_related('user')
    }

    submitted_ids = set(student_statuses.keys())
    foreign_ids = submitted_ids - set(valid_students.keys())
    if foreign_ids:
        raise ValidationError('Cannot enter results for students outside the selected class.')

    valid_choices = {SemesterResult.Status.PASS, SemesterResult.Status.FAIL}
    created_count = 0
    updated_count = 0
    saved_results = []
    clean_reason = reason.strip()

    for student_id, student in valid_students.items():
        if student_id not in student_statuses:
            continue
        new_status = student_statuses[student_id]
        if new_status not in valid_choices:
            raise ValidationError('Result status must be PASS or FAIL.')

        existing = SemesterResult.objects.filter(
            student=student,
            subject=subject,
            semester=semester,
            academic_year=academic_year,
        ).first()

        if existing is None:
            result = SemesterResult.objects.create(
                student=student,
                subject=subject,
                class_division=class_division,
                semester=semester,
                academic_year=academic_year,
                status=new_status,
                entered_by=teacher,
            )
            ResultAuditLog.objects.create(
                result=result,
                previous_status=None,
                new_status=new_status,
                changed_by=teacher,
                reason=clean_reason or 'Initial result entry',
            )
            created_count += 1
            saved_results.append(result)
        else:
            if existing.status != new_status or existing.class_division_id != class_division.pk:
                prev_status = existing.status
                existing.status = new_status
                existing.class_division = class_division
                existing.entered_by = teacher
                existing.save()
                if prev_status != new_status:
                    ResultAuditLog.objects.create(
                        result=existing,
                        previous_status=prev_status,
                        new_status=new_status,
                        changed_by=teacher,
                        reason=clean_reason or 'Result status updated',
                    )
                    updated_count += 1
            saved_results.append(existing)

    log_security_event(
        actor=teacher,
        action='SEMESTER_RESULTS_SAVED',
        target_model='SemesterResult',
        target_id=f'{subject.code}-{class_division.pk}-{academic_year}-S{semester}',
        details={
            'subject': subject.code,
            'class': str(class_division),
            'academic_year': academic_year,
            'semester': semester,
            'created': created_count,
            'updated': updated_count,
        },
        request=request,
    )
    return saved_results, created_count, updated_count

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.accounts.audit import log_security_event
from apps.accounts.models import StudentProfile
from apps.attendance.models import AttendanceRecord, AttendanceSession


@transaction.atomic
def save_attendance_session(
    *,
    teacher,
    assignment,
    date,
    session_number,
    session_status,
    remarks,
    student_statuses,
    request=None,
):
    """
    Create or update an AttendanceSession and its AttendanceRecords atomically.
    Enforces teaching assignment ownership and rejects students outside the selected class.
    """
    if assignment.teacher_id != teacher.pk or not assignment.is_active:
        raise PermissionDenied('You are not assigned to teach this class and subject.')

    valid_students = {
        sp.pk: sp
        for sp in StudentProfile.objects.filter(
            class_division=assignment.class_division,
            status=StudentProfile.Status.ACTIVE,
        ).select_related('user')
    }

    submitted_ids = set(student_statuses.keys())
    foreign_ids = submitted_ids - set(valid_students.keys())
    if foreign_ids:
        raise ValidationError('Attendance cannot include students outside the selected class.')

    session, created = AttendanceSession.objects.update_or_create(
        class_division=assignment.class_division,
        subject=assignment.subject,
        date=date,
        session_number=session_number,
        defaults={
            'teaching_assignment': assignment,
            'teacher': teacher,
            'status': session_status,
            'is_scheduled': True,
            'remarks': remarks.strip(),
        },
    )

    valid_statuses = {AttendanceRecord.Status.PRESENT, AttendanceRecord.Status.ABSENT}
    present_count = 0
    absent_count = 0

    for student_id, student in valid_students.items():
        status = student_statuses.get(student_id, AttendanceRecord.Status.ABSENT)
        if status not in valid_statuses:
            raise ValidationError('Invalid attendance status supplied.')
        AttendanceRecord.objects.update_or_create(
            session=session,
            student=student,
            defaults={'status': status},
        )
        if status == AttendanceRecord.Status.PRESENT:
            present_count += 1
        else:
            absent_count += 1

    log_security_event(
        actor=teacher,
        action='ATTENDANCE_SESSION_CREATED' if created else 'ATTENDANCE_SESSION_UPDATED',
        target_model='AttendanceSession',
        target_id=session.pk,
        details={
            'subject': assignment.subject.code,
            'class': str(assignment.class_division),
            'date': str(date),
            'session_number': session_number,
            'status': session_status,
            'present': present_count,
            'absent': absent_count,
        },
        request=request,
    )
    return session


@transaction.atomic
def toggle_session_cancelled(*, teacher, session, request=None):
    """Toggle a teacher's session between CONDUCTED and CANCELLED."""
    if session.teacher_id != teacher.pk:
        raise PermissionDenied('You can only update your own attendance sessions.')

    if session.status == AttendanceSession.Status.CANCELLED:
        session.status = AttendanceSession.Status.CONDUCTED
    else:
        session.status = AttendanceSession.Status.CANCELLED
    session.save()

    log_security_event(
        actor=teacher,
        action='ATTENDANCE_SESSION_STATUS_TOGGLED',
        target_model='AttendanceSession',
        target_id=session.pk,
        details={'status': session.status, 'date': str(session.date)},
        request=request,
    )
    return session

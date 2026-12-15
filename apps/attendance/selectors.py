from collections import defaultdict

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404

from apps.academics.models import ClassDivision, Subject, TeachingAssignment
from apps.academics.selectors import (
    _assert_admin_department_access,
    _filter_by_admin_department_scope,
)
from apps.accounts.models import RoleAssignment, StudentProfile
from apps.attendance.models import AttendanceRecord, AttendanceSession


def calculate_attendance_percentage(present_sessions, conducted_sessions):
    """Attendance Percentage = (Present Sessions / Conducted Sessions) * 100, excluding cancelled/unscheduled."""
    if not conducted_sessions or conducted_sessions <= 0:
        return 0.0
    return round((present_sessions / conducted_sessions) * 100, 2)


def get_teacher_assignments_for_user(user):
    if not user or not user.is_authenticated or not user.is_teacher:
        return TeachingAssignment.objects.none()
    return (
        TeachingAssignment.objects.filter(
            teacher=user,
            is_active=True,
            subject__is_active=True,
            class_division__is_active=True,
        )
        .select_related('subject', 'class_division', 'class_division__department')
        .order_by('class_division__year_of_study', 'class_division__division_name', 'subject__code')
    )


def get_teacher_assignment_or_403(user, assignment_pk):
    assignment = get_object_or_404(
        TeachingAssignment.objects.select_related('subject', 'class_division', 'class_division__department'),
        pk=assignment_pk,
    )
    if assignment.teacher_id != user.pk or not assignment.is_active:
        raise PermissionDenied('You are not authorized to mark attendance for this class or subject.')
    return assignment


def get_teacher_sessions_queryset(user, *, assignment_id=None, date_val=None):
    if not user or not user.is_authenticated or not user.is_teacher:
        return AttendanceSession.objects.none()

    qs = (
        AttendanceSession.objects.filter(teacher=user)
        .select_related('class_division', 'class_division__department', 'subject', 'teaching_assignment')
        .annotate(
            present_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.PRESENT)),
            absent_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.ABSENT)),
        )
    )
    if assignment_id:
        qs = qs.filter(teaching_assignment_id=assignment_id)
    if date_val:
        qs = qs.filter(date=date_val)
    return qs.order_by('-date', '-session_number', 'class_division')


def get_student_attendance_summary(student_profile):
    """
    Compute overall, subject-wise, and date-by-date attendance strictly for one student.
    Cancelled and unscheduled sessions are excluded from conducted/present/absent counts.
    """
    if student_profile is None:
        return {
            'overall': {
                'conducted_sessions': 0,
                'present_sessions': 0,
                'absent_sessions': 0,
                'percentage': 0.0,
            },
            'by_subject': [],
            'history': [],
        }

    all_records = list(
        AttendanceRecord.objects.filter(student=student_profile)
        .select_related('session', 'session__subject', 'session__class_division', 'session__teacher')
        .order_by('-session__date', '-session__session_number')
    )

    subject_buckets = defaultdict(lambda: {'subject': None, 'conducted': 0, 'present': 0, 'absent': 0})
    total_conducted = 0
    total_present = 0
    total_absent = 0

    for record in all_records:
        session = record.session
        if not session.counts_toward_percentage:
            continue

        subj = session.subject
        bucket = subject_buckets[subj.pk]
        bucket['subject'] = subj
        bucket['conducted'] += 1
        total_conducted += 1

        if record.status == AttendanceRecord.Status.PRESENT:
            bucket['present'] += 1
            total_present += 1
        else:
            bucket['absent'] += 1
            total_absent += 1

    by_subject = []
    for bucket in sorted(subject_buckets.values(), key=lambda b: b['subject'].code):
        by_subject.append(
            {
                'subject': bucket['subject'],
                'conducted_sessions': bucket['conducted'],
                'present_sessions': bucket['present'],
                'absent_sessions': bucket['absent'],
                'percentage': calculate_attendance_percentage(bucket['present'], bucket['conducted']),
            }
        )

    return {
        'overall': {
            'conducted_sessions': total_conducted,
            'present_sessions': total_present,
            'absent_sessions': total_absent,
            'percentage': calculate_attendance_percentage(total_present, total_conducted),
        },
        'by_subject': by_subject,
        'history': all_records,
    }


def get_admin_attendance_overview(
    user,
    *,
    department_id=None,
    class_division_id=None,
    subject_id=None,
    date_val=None,
    threshold=75.0,
):
    """Return attendance summary, sessions, and low-attendance students scoped to admin permissions."""
    if not user or not user.has_any_role([RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN]):
        raise PermissionDenied('Administrative role required.')

    sessions_qs = AttendanceSession.objects.select_related(
        'class_division', 'class_division__department', 'subject', 'teacher'
    ).annotate(
        present_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.PRESENT)),
        absent_count=Count('records', filter=Q(records__status=AttendanceRecord.Status.ABSENT)),
    )

    if user.is_main_admin:
        if department_id:
            sessions_qs = sessions_qs.filter(class_division__department_id=department_id)
    else:
        allowed_dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
        sessions_qs = sessions_qs.filter(class_division__department_id__in=allowed_dept_ids)
        if department_id:
            if int(department_id) not in allowed_dept_ids:
                sessions_qs = sessions_qs.none()
            else:
                sessions_qs = sessions_qs.filter(class_division__department_id=department_id)

    if class_division_id:
        sessions_qs = sessions_qs.filter(class_division_id=class_division_id)
    if subject_id:
        sessions_qs = sessions_qs.filter(subject_id=subject_id)
    if date_val:
        sessions_qs = sessions_qs.filter(date=date_val)

    sessions = list(sessions_qs.order_by('-date', '-session_number'))

    conducted_sessions = [s for s in sessions if s.counts_toward_percentage]
    cancelled_sessions = [s for s in sessions if s.status == AttendanceSession.Status.CANCELLED]

    total_present_records = sum(s.present_count for s in conducted_sessions)
    total_conducted_records = sum(s.present_count + s.absent_count for s in conducted_sessions)
    average_percentage = calculate_attendance_percentage(
        total_present_records, total_conducted_records
    )

    # Low-attendance students computed from valid conducted records matching current filters
    record_qs = AttendanceRecord.objects.filter(
        session__in=conducted_sessions
    ).select_related('student', 'student__user', 'student__department', 'student__class_division')

    student_stats_map = defaultdict(lambda: {'student': None, 'present': 0, 'conducted': 0})
    for rec in record_qs:
        entry = student_stats_map[rec.student_id]
        entry['student'] = rec.student
        entry['conducted'] += 1
        if rec.status == AttendanceRecord.Status.PRESENT:
            entry['present'] += 1

    low_attendance_students = []
    for entry in student_stats_map.values():
        pct = calculate_attendance_percentage(entry['present'], entry['conducted'])
        if entry['conducted'] > 0 and pct < threshold:
            low_attendance_students.append(
                {
                    'student': entry['student'],
                    'present_sessions': entry['present'],
                    'conducted_sessions': entry['conducted'],
                    'percentage': pct,
                }
            )
    low_attendance_students.sort(key=lambda item: (item['percentage'], item['student'].register_number))

    scoped_classes = _filter_by_admin_department_scope(
        user,
        ClassDivision.objects.select_related('department'),
        department_id=department_id,
    )
    scoped_subjects = _filter_by_admin_department_scope(
        user,
        Subject.objects.select_related('department'),
        department_id=department_id,
    )

    return {
        'sessions': sessions,
        'conducted_count': len(conducted_sessions),
        'cancelled_count': len(cancelled_sessions),
        'average_percentage': average_percentage,
        'low_attendance_students': low_attendance_students,
        'scoped_classes': scoped_classes,
        'scoped_subjects': scoped_subjects,
    }


def get_session_for_admin_or_403(user, session_pk):
    session = get_object_or_404(
        AttendanceSession.objects.select_related(
            'class_division', 'class_division__department', 'subject', 'teacher'
        ),
        pk=session_pk,
    )
    _assert_admin_department_access(user, session.class_division.department_id, 'attendance sessions')
    return session

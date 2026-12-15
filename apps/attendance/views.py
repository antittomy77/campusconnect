from datetime import date as dt_date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.academics.selectors import get_manageable_departments
from apps.accounts.models import RoleAssignment, StudentProfile
from apps.accounts.permissions import role_required
from apps.attendance.forms import AttendanceSessionFilterForm, AttendanceSessionMetaForm
from apps.attendance.models import AttendanceRecord, AttendanceSession
from apps.attendance.selectors import (
    get_admin_attendance_overview,
    get_session_for_admin_or_403,
    get_student_attendance_summary,
    get_teacher_assignment_or_403,
    get_teacher_assignments_for_user,
    get_teacher_sessions_queryset,
)
from apps.attendance.services import save_attendance_session, toggle_session_cancelled


@role_required(RoleAssignment.Role.TEACHER)
def teacher_attendance_dashboard_view(request):
    assignments = get_teacher_assignments_for_user(request.user)
    recent_sessions = get_teacher_sessions_queryset(request.user)[:8]
    return render(
        request,
        'attendance/teacher_dashboard.html',
        {
            'assignments': assignments,
            'recent_sessions': recent_sessions,
            'today': timezone.localdate().isoformat(),
        },
    )


@role_required(RoleAssignment.Role.TEACHER)
def teacher_mark_attendance_view(request):
    assignments = get_teacher_assignments_for_user(request.user)
    if not assignments.exists():
        messages.warning(
            request,
            'You do not have any active teaching assignments yet. Contact your Department Administrator.',
        )
        return redirect('attendance:teacher_dashboard')

    selected_assignment = None
    selected_date = timezone.localdate()
    session_number = 1

    if request.method == 'POST':
        assignment_id = request.POST.get('assignment')
        date_str = request.POST.get('date', '').strip()
        session_num_str = request.POST.get('session_number', '1').strip()

        if not assignment_id or not assignment_id.isdigit():
            messages.error(request, 'Please select a valid assigned class and subject.')
            return redirect('attendance:teacher_mark')

        selected_assignment = get_teacher_assignment_or_403(request.user, int(assignment_id))

        try:
            selected_date = dt_date.fromisoformat(date_str)
            session_number = max(1, int(session_num_str))
        except ValueError:
            messages.error(request, 'Please provide a valid date and session number.')
            return redirect('attendance:teacher_mark')

        meta_form = AttendanceSessionMetaForm(request.POST)
        if meta_form.is_valid():
            students = list(
                StudentProfile.objects.filter(
                    class_division=selected_assignment.class_division,
                    status=StudentProfile.Status.ACTIVE,
                )
                .select_related('user')
                .order_by('register_number')
            )
            student_statuses = {}
            for sp in students:
                val = request.POST.get(f'student_{sp.pk}', AttendanceRecord.Status.ABSENT)
                student_statuses[sp.pk] = val

            # Reject any tampered student_<id> fields outside this class
            for key in request.POST:
                if key.startswith('student_'):
                    raw_id = key.removeprefix('student_')
                    if raw_id.isdigit() and int(raw_id) not in student_statuses:
                        student_statuses[int(raw_id)] = request.POST[key]

            try:
                session = save_attendance_session(
                    teacher=request.user,
                    assignment=selected_assignment,
                    date=selected_date,
                    session_number=session_number,
                    session_status=meta_form.cleaned_data['status'],
                    remarks=meta_form.cleaned_data['remarks'],
                    student_statuses=student_statuses,
                    request=request,
                )
                messages.success(
                    request,
                    f'Attendance saved for {session.subject.code} ({session.class_division}) '
                    f'on {session.date} [Session {session.session_number} - {session.get_status_display()}].',
                )
                return redirect(
                    f"{reverse('attendance:teacher_mark')}?assignment={selected_assignment.pk}&date={selected_date.isoformat()}&session_number={session_number}"
                )
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
    else:
        filter_form = AttendanceSessionFilterForm(
            request.GET or None,
            assignments_qs=assignments,
        )
        if request.GET.get('assignment'):
            if request.GET.get('assignment', '').isdigit():
                selected_assignment = get_teacher_assignment_or_403(
                    request.user, int(request.GET['assignment'])
                )
            if request.GET.get('date'):
                try:
                    selected_date = dt_date.fromisoformat(request.GET['date'])
                except ValueError:
                    pass
            if request.GET.get('session_number', '').isdigit():
                session_number = max(1, int(request.GET['session_number']))
        elif assignments.count() == 1:
            selected_assignment = assignments.first()

    filter_form = AttendanceSessionFilterForm(
        initial={
            'assignment': selected_assignment,
            'date': selected_date,
            'session_number': session_number,
        },
        assignments_qs=assignments,
    )

    students_with_status = []
    existing_session = None
    meta_form = AttendanceSessionMetaForm()

    if selected_assignment:
        existing_session = AttendanceSession.objects.filter(
            class_division=selected_assignment.class_division,
            subject=selected_assignment.subject,
            date=selected_date,
            session_number=session_number,
        ).first()

        existing_map = {}
        if existing_session:
            meta_form = AttendanceSessionMetaForm(
                initial={
                    'status': existing_session.status,
                    'remarks': existing_session.remarks,
                }
            )
            existing_map = dict(
                existing_session.records.values_list('student_id', 'status')
            )

        roster = (
            StudentProfile.objects.filter(
                class_division=selected_assignment.class_division,
                status=StudentProfile.Status.ACTIVE,
            )
            .select_related('user')
            .order_by('register_number')
        )
        for sp in roster:
            students_with_status.append(
                {
                    'profile': sp,
                    'status': existing_map.get(sp.pk, AttendanceRecord.Status.PRESENT),
                }
            )

    return render(
        request,
        'attendance/teacher_mark.html',
        {
            'filter_form': filter_form,
            'meta_form': meta_form,
            'selected_assignment': selected_assignment,
            'selected_date': selected_date,
            'session_number': session_number,
            'existing_session': existing_session,
            'students_with_status': students_with_status,
        },
    )


@role_required(RoleAssignment.Role.TEACHER)
def teacher_attendance_history_view(request):
    assignments = get_teacher_assignments_for_user(request.user)
    assignment_filter = request.GET.get('assignment', '').strip()
    date_filter = request.GET.get('date', '').strip()

    assignment_id = int(assignment_filter) if assignment_filter.isdigit() else None
    date_val = None
    if date_filter:
        try:
            date_val = dt_date.fromisoformat(date_filter)
        except ValueError:
            date_filter = ''

    sessions = get_teacher_sessions_queryset(
        request.user,
        assignment_id=assignment_id,
        date_val=date_val,
    )

    return render(
        request,
        'attendance/teacher_history.html',
        {
            'sessions': sessions,
            'assignments': assignments,
            'assignment_filter': assignment_filter,
            'date_filter': date_filter,
        },
    )


@role_required(RoleAssignment.Role.TEACHER)
@require_POST
def teacher_toggle_session_view(request, pk):
    session = get_object_or_404(AttendanceSession, pk=pk)
    toggle_session_cancelled(teacher=request.user, session=session, request=request)
    messages.info(
        request,
        f'Session {session.date} (#{session.session_number}) marked as {session.get_status_display()}.',
    )
    return redirect('attendance:teacher_history')


@role_required(RoleAssignment.Role.STUDENT)
def student_attendance_dashboard_view(request):
    student_profile = (
        StudentProfile.objects.select_related('department', 'class_division', 'user')
        .filter(user=request.user)
        .first()
    )
    summary = get_student_attendance_summary(student_profile)
    return render(
        request,
        'attendance/student_dashboard.html',
        {
            'student_profile': student_profile,
            'summary': summary,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def admin_attendance_dashboard_view(request):
    dept_filter = request.GET.get('department', '').strip()
    class_filter = request.GET.get('class_division', '').strip()
    subject_filter = request.GET.get('subject', '').strip()
    date_filter = request.GET.get('date', '').strip()
    threshold_str = request.GET.get('threshold', '75').strip()

    department_id = int(dept_filter) if dept_filter.isdigit() else None
    class_division_id = int(class_filter) if class_filter.isdigit() else None
    subject_id = int(subject_filter) if subject_filter.isdigit() else None
    date_val = None
    if date_filter:
        try:
            date_val = dt_date.fromisoformat(date_filter)
        except ValueError:
            date_filter = ''

    try:
        threshold = float(threshold_str)
    except ValueError:
        threshold = 75.0

    overview = get_admin_attendance_overview(
        request.user,
        department_id=department_id,
        class_division_id=class_division_id,
        subject_id=subject_id,
        date_val=date_val,
        threshold=threshold,
    )
    manageable_depts = get_manageable_departments(request.user, active_only=False)

    return render(
        request,
        'attendance/admin_dashboard.html',
        {
            'overview': overview,
            'manageable_depts': manageable_depts,
            'dept_filter': dept_filter,
            'class_filter': class_filter,
            'subject_filter': subject_filter,
            'date_filter': date_filter,
            'threshold': int(threshold) if threshold.is_integer() else threshold,
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN)
def admin_session_detail_view(request, pk):
    session = get_session_for_admin_or_403(request.user, pk)
    records = session.records.select_related('student', 'student__user').order_by(
        'student__register_number'
    )
    return render(
        request,
        'attendance/admin_session_detail.html',
        {'session': session, 'records': records},
    )

from collections import defaultdict

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404

from apps.academics.models import ClassDivision, Subject, TeachingAssignment
from apps.academics.selectors import (
    _assert_admin_department_access,
    _filter_by_admin_department_scope,
)
from apps.accounts.models import RoleAssignment
from apps.results.models import SemesterResult


def get_teacher_result_assignments(user):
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
        .order_by('-academic_year', 'class_division__year_of_study', 'class_division__division_name', 'subject__code')
    )


def verify_teacher_assignment_or_403(user, *, class_division, subject, academic_year):
    assignment = (
        TeachingAssignment.objects.filter(
            teacher=user,
            class_division=class_division,
            subject=subject,
            academic_year=academic_year,
            is_active=True,
            subject__is_active=True,
            class_division__is_active=True,
        )
        .select_related('subject', 'class_division', 'class_division__department')
        .first()
    )
    if assignment is None:
        raise PermissionDenied(
            'You are not assigned to enter or view results for this class, subject, and academic year.'
        )
    return assignment


def get_teacher_submitted_results(
    user,
    *,
    class_division_id=None,
    subject_id=None,
    semester=None,
    academic_year=None,
):
    """Return SemesterResult rows strictly scoped to the teacher's active teaching assignments."""
    assignments = list(get_teacher_result_assignments(user))
    if not assignments:
        return SemesterResult.objects.none()

    scope_q = Q()
    for ta in assignments:
        scope_q |= Q(
            subject_id=ta.subject_id,
            class_division_id=ta.class_division_id,
            academic_year=ta.academic_year,
        )

    qs = SemesterResult.objects.filter(scope_q).select_related(
        'student', 'student__user', 'subject', 'class_division', 'entered_by'
    )
    if class_division_id:
        qs = qs.filter(class_division_id=class_division_id)
    if subject_id:
        qs = qs.filter(subject_id=subject_id)
    if semester:
        qs = qs.filter(semester=semester)
    if academic_year:
        qs = qs.filter(academic_year=academic_year)

    return qs.order_by('-academic_year', '-semester', 'class_division', 'subject__code', 'student__register_number')


def get_student_results_summary(student_profile, *, academic_year=None, semester=None):
    """
    Return semester-wise results for a single student.
    Supply count is calculated strictly per (student, semester, academic_year) and never combined across semesters.
    """
    if student_profile is None:
        return {
            'available_years': [],
            'available_semesters': [],
            'semester_groups': [],
            'selected_group': None,
        }

    all_student_results = list(
        SemesterResult.objects.filter(student=student_profile)
        .select_related('subject', 'class_division', 'entered_by')
        .order_by('-academic_year', '-semester', 'subject__code')
    )

    available_years = sorted({r.academic_year for r in all_student_results}, reverse=True)
    available_semesters = sorted({r.semester for r in all_student_results})

    grouped = defaultdict(list)
    for res in all_student_results:
        if academic_year and res.academic_year != academic_year:
            continue
        if semester and res.semester != semester:
            continue
        grouped[(res.academic_year, res.semester)].append(res)

    semester_groups = []
    for (yr, sem), res_list in sorted(grouped.items(), key=lambda kv: (-kv[0][0], -kv[0][1])):
        total_subjects = len(res_list)
        failed_count = sum(1 for r in res_list if r.status == SemesterResult.Status.FAIL)
        passed_count = total_subjects - failed_count
        semester_groups.append(
            {
                'academic_year': yr,
                'semester': sem,
                'results': res_list,
                'total_subjects': total_subjects,
                'passed_count': passed_count,
                'failed_count': failed_count,
                'supply_count': failed_count,
            }
        )

    selected_group = semester_groups[0] if semester_groups else None
    return {
        'available_years': available_years,
        'available_semesters': available_semesters,
        'semester_groups': semester_groups,
        'selected_group': selected_group,
    }


def get_admin_results_overview(
    user,
    *,
    department_id=None,
    class_division_id=None,
    division_name='',
    academic_year=None,
    semester=None,
    subject_id=None,
):
    """Return department-scoped (or college-wide for Main Admin) semester results and pass/fail summaries."""
    if not user or not user.has_any_role([RoleAssignment.Role.MAIN_ADMIN, RoleAssignment.Role.DEPT_ADMIN]):
        raise PermissionDenied('Administrative role required.')

    qs = SemesterResult.objects.select_related(
        'student',
        'student__user',
        'student__department',
        'subject',
        'subject__department',
        'class_division',
        'entered_by',
    )

    if user.is_main_admin:
        if department_id:
            qs = qs.filter(subject__department_id=department_id)
    else:
        allowed_dept_ids = user.get_department_ids_for_role(RoleAssignment.Role.DEPT_ADMIN)
        qs = qs.filter(subject__department_id__in=allowed_dept_ids)
        if department_id:
            if int(department_id) not in allowed_dept_ids:
                qs = qs.none()
            else:
                qs = qs.filter(subject__department_id=department_id)

    if class_division_id:
        qs = qs.filter(class_division_id=class_division_id)
    if division_name:
        qs = qs.filter(class_division__division_name__iexact=division_name.strip())
    if academic_year:
        qs = qs.filter(academic_year=academic_year)
    if semester:
        qs = qs.filter(semester=semester)
    if subject_id:
        qs = qs.filter(subject_id=subject_id)

    results = list(
        qs.order_by('-academic_year', '-semester', 'student__register_number', 'subject__code')
    )
    total_records = len(results)
    pass_count = sum(1 for r in results if r.status == SemesterResult.Status.PASS)
    fail_count = total_records - pass_count
    pass_percentage = round((pass_count / total_records) * 100, 2) if total_records > 0 else 0.0

    # Per-(student, semester, academic_year) supply summary (never combining semesters)
    student_sem_map = defaultdict(
        lambda: {'student': None, 'academic_year': None, 'semester': None, 'total': 0, 'pass': 0, 'fail': 0}
    )
    for r in results:
        key = (r.student_id, r.academic_year, r.semester)
        bucket = student_sem_map[key]
        bucket['student'] = r.student
        bucket['academic_year'] = r.academic_year
        bucket['semester'] = r.semester
        bucket['total'] += 1
        if r.status == SemesterResult.Status.PASS:
            bucket['pass'] += 1
        else:
            bucket['fail'] += 1

    student_summaries = []
    for bucket in student_sem_map.values():
        student_summaries.append(
            {
                'student': bucket['student'],
                'academic_year': bucket['academic_year'],
                'semester': bucket['semester'],
                'total_subjects': bucket['total'],
                'passed_count': bucket['pass'],
                'failed_count': bucket['fail'],
                'supply_count': bucket['fail'],
            }
        )
    student_summaries.sort(
        key=lambda x: (-x['academic_year'], -x['semester'], x['student'].register_number)
    )

    scoped_classes = _filter_by_admin_department_scope(
        user, ClassDivision.objects.select_related('department'), department_id=department_id
    )
    scoped_divisions = sorted(
        set(scoped_classes.values_list('division_name', flat=True))
    )
    scoped_subjects = _filter_by_admin_department_scope(
        user, Subject.objects.select_related('department'), department_id=department_id
    )
    available_years = sorted({r.academic_year for r in results}, reverse=True)

    return {
        'results': results,
        'total_records': total_records,
        'pass_count': pass_count,
        'fail_count': fail_count,
        'pass_percentage': pass_percentage,
        'student_summaries': student_summaries,
        'scoped_classes': scoped_classes,
        'scoped_divisions': scoped_divisions,
        'scoped_subjects': scoped_subjects,
        'available_years': available_years,
    }


def get_result_for_audit_or_403(user, result_pk):
    result = get_object_or_404(
        SemesterResult.objects.select_related(
            'student', 'student__user', 'subject', 'subject__department', 'class_division', 'entered_by'
        ),
        pk=result_pk,
    )
    if user.is_main_admin:
        return result
    if user.is_dept_admin:
        _assert_admin_department_access(user, result.subject.department_id, 'semester results')
        return result
    if user.is_teacher:
        has_ta = TeachingAssignment.objects.filter(
            teacher=user,
            subject=result.subject,
            class_division=result.class_division,
            academic_year=result.academic_year,
            is_active=True,
        ).exists()
        if has_ta or result.entered_by_id == user.pk:
            return result
    raise PermissionDenied('You do not have permission to view this result audit log.')

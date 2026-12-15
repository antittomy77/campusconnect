from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import ClassDivision, Department, Subject, TeachingAssignment
from apps.accounts.models import RoleAssignment, StudentProfile, TeacherProfile
from apps.attendance.models import AttendanceRecord, AttendanceSession
from apps.attendance.selectors import (
    calculate_attendance_percentage,
    get_student_attendance_summary,
)

User = get_user_model()


class AttendanceManagementTests(TestCase):
    def setUp(self):
        self.dept_cse = Department.objects.create(code='CSE', name='Computer Science')
        self.dept_ece = Department.objects.create(code='ECE', name='Electronics')

        self.main_admin = User.objects.create_superuser(
            username='mainadmin',
            email='mainadmin@campusconnect.edu',
            full_name='Main Admin',
            password='StrongPass!2026',
        )
        RoleAssignment.objects.create(
            user=self.main_admin,
            role=RoleAssignment.Role.MAIN_ADMIN,
            department=None,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )

        # Dept Admin for CSE
        self.cse_admin = User.objects.create_user(
            username='hod_cse',
            email='hod.cse@campusconnect.edu',
            full_name='Dr. Priya Nair',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=self.cse_admin,
            role=RoleAssignment.Role.DEPT_ADMIN,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )

        # Two Teachers: one in CSE, one in ECE
        self.cse_teacher_user = User.objects.create_user(
            username='EMP-CSE-01',
            email='kavita@campusconnect.edu',
            full_name='Dr. Kavita Rao',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=self.cse_teacher_user,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.cse_admin,
            approved_at=timezone.now(),
        )
        TeacherProfile.objects.create(
            user=self.cse_teacher_user,
            employee_id='EMP-CSE-01',
            department=self.dept_cse,
            designation='Assistant Professor',
            subject_specialization='Data Structures, DBMS',
            created_by=self.cse_admin,
        )

        self.ece_teacher_user = User.objects.create_user(
            username='EMP-ECE-01',
            email='suresh@campusconnect.edu',
            full_name='Prof. Suresh Babu',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=self.ece_teacher_user,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_ece,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )
        TeacherProfile.objects.create(
            user=self.ece_teacher_user,
            employee_id='EMP-ECE-01',
            department=self.dept_ece,
            designation='Professor',
            subject_specialization='VLSI',
            created_by=self.main_admin,
        )

        # Classes & Subjects
        year = timezone.now().year
        self.cse_div_a = ClassDivision.objects.create(
            department=self.dept_cse,
            academic_year=year,
            year_of_study=2,
            semester=3,
            division_name='A',
        )
        self.ece_div_a = ClassDivision.objects.create(
            department=self.dept_ece,
            academic_year=year,
            year_of_study=2,
            semester=3,
            division_name='A',
        )

        self.subj_ds = Subject.objects.create(
            department=self.dept_cse, code='CS301', name='Data Structures', semester=3
        )
        self.subj_dbms = Subject.objects.create(
            department=self.dept_cse, code='CS302', name='Database Management', semester=3
        )
        self.subj_vlsi = Subject.objects.create(
            department=self.dept_ece, code='EC301', name='VLSI Design', semester=3
        )

        # Teaching Assignments
        self.ta_ds = TeachingAssignment.objects.create(
            teacher=self.cse_teacher_user,
            subject=self.subj_ds,
            class_division=self.cse_div_a,
            academic_year=year,
            assigned_by=self.cse_admin,
        )
        self.ta_dbms = TeachingAssignment.objects.create(
            teacher=self.cse_teacher_user,
            subject=self.subj_dbms,
            class_division=self.cse_div_a,
            academic_year=year,
            assigned_by=self.cse_admin,
        )
        self.ta_vlsi = TeachingAssignment.objects.create(
            teacher=self.ece_teacher_user,
            subject=self.subj_vlsi,
            class_division=self.ece_div_a,
            academic_year=year,
            assigned_by=self.main_admin,
        )

        # Students: 2 in CSE Y2-A, 1 in ECE Y2-A
        self.stud_cse_1 = self._make_student('2025CSE001', 'Arjun Menon', self.dept_cse, self.cse_div_a)
        self.stud_cse_2 = self._make_student('2025CSE002', 'Divya Nair', self.dept_cse, self.cse_div_a)
        self.stud_ece_1 = self._make_student('2025ECE001', 'Meera Rao', self.dept_ece, self.ece_div_a)

    def _make_student(self, reg_no, name, dept, class_div):
        u = User.objects.create_user(
            username=reg_no,
            email=f'{reg_no.lower()}@campusconnect.edu',
            full_name=name,
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=u,
            role=RoleAssignment.Role.STUDENT,
            department=dept,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )
        return StudentProfile.objects.create(
            user=u,
            register_number=reg_no,
            department=dept,
            admission_year=2025,
            current_year=2,
            semester=3,
            class_division=class_div,
            status=StudentProfile.Status.ACTIVE,
            created_by=self.main_admin,
        )

    def test_percentage_helper_zero_division_and_formula(self):
        self.assertEqual(calculate_attendance_percentage(0, 0), 0.0)
        self.assertEqual(calculate_attendance_percentage(3, 4), 75.0)
        self.assertEqual(calculate_attendance_percentage(2, 3), 66.67)

    def test_teacher_marks_updates_and_prevents_duplicates_and_foreign_students(self):
        self.client.force_login(self.cse_teacher_user)

        # Teacher dashboard shows only assigned classes
        dash = self.client.get(reverse('attendance:teacher_dashboard'))
        self.assertContains(dash, 'CS301')
        self.assertNotContains(dash, 'EC301')

        # Mark attendance for CS301 on 2026-12-10 Session 1
        post_resp = self.client.post(
            reverse('attendance:teacher_mark'),
            {
                'assignment': self.ta_ds.pk,
                'date': '2026-12-10',
                'session_number': '1',
                'status': AttendanceSession.Status.CONDUCTED,
                'remarks': 'Trees & Graphs',
                f'student_{self.stud_cse_1.pk}': 'PRESENT',
                f'student_{self.stud_cse_2.pk}': 'ABSENT',
            },
        )
        self.assertEqual(post_resp.status_code, 302)
        self.assertEqual(AttendanceSession.objects.count(), 1)
        self.assertEqual(AttendanceRecord.objects.count(), 2)

        # Re-submitting same class/subject/date/session updates instead of duplicating
        self.client.post(
            reverse('attendance:teacher_mark'),
            {
                'assignment': self.ta_ds.pk,
                'date': '2026-12-10',
                'session_number': '1',
                'status': AttendanceSession.Status.CONDUCTED,
                'remarks': 'Updated',
                f'student_{self.stud_cse_1.pk}': 'PRESENT',
                f'student_{self.stud_cse_2.pk}': 'PRESENT',
            },
        )
        self.assertEqual(AttendanceSession.objects.count(), 1)
        self.assertEqual(AttendanceRecord.objects.count(), 2)
        rec2 = AttendanceRecord.objects.get(student=self.stud_cse_2)
        self.assertEqual(rec2.status, AttendanceRecord.Status.PRESENT)

        # Foreign student outside selected class must be rejected
        tamper_resp = self.client.post(
            reverse('attendance:teacher_mark'),
            {
                'assignment': self.ta_ds.pk,
                'date': '2026-12-11',
                'session_number': '1',
                'status': AttendanceSession.Status.CONDUCTED,
                'remarks': '',
                f'student_{self.stud_cse_1.pk}': 'PRESENT',
                f'student_{self.stud_cse_2.pk}': 'PRESENT',
                f'student_{self.stud_ece_1.pk}': 'PRESENT',
            },
        )
        self.assertEqual(tamper_resp.status_code, 200)
        self.assertContains(tamper_resp, 'outside the selected class')
        self.assertFalse(AttendanceSession.objects.filter(date=date(2026, 12, 11)).exists())

        # Teacher cannot mark attendance for ECE assignment (403)
        unauth_resp = self.client.get(
            reverse('attendance:teacher_mark'),
            {'assignment': self.ta_vlsi.pk, 'date': '2026-12-10', 'session_number': '1'},
        )
        self.assertEqual(unauth_resp.status_code, 403)

    def test_cancelled_and_unscheduled_sessions_excluded_from_student_calculations(self):
        # Conducted CS301 Session 1: stud1 PRESENT, stud2 ABSENT
        s1 = AttendanceSession.objects.create(
            teaching_assignment=self.ta_ds,
            class_division=self.cse_div_a,
            subject=self.subj_ds,
            teacher=self.cse_teacher_user,
            date=date(2026, 12, 1),
            session_number=1,
            status=AttendanceSession.Status.CONDUCTED,
            is_scheduled=True,
        )
        AttendanceRecord.objects.create(session=s1, student=self.stud_cse_1, status='PRESENT')
        AttendanceRecord.objects.create(session=s1, student=self.stud_cse_2, status='ABSENT')

        # Cancelled CS301 Session 2: MUST be excluded
        s2_cancelled = AttendanceSession.objects.create(
            teaching_assignment=self.ta_ds,
            class_division=self.cse_div_a,
            subject=self.subj_ds,
            teacher=self.cse_teacher_user,
            date=date(2026, 12, 2),
            session_number=1,
            status=AttendanceSession.Status.CANCELLED,
            is_scheduled=True,
        )
        AttendanceRecord.objects.create(session=s2_cancelled, student=self.stud_cse_1, status='ABSENT')
        AttendanceRecord.objects.create(session=s2_cancelled, student=self.stud_cse_2, status='ABSENT')

        # Unscheduled CS301 Session 3: MUST be excluded
        s3_unsched = AttendanceSession.objects.create(
            teaching_assignment=self.ta_ds,
            class_division=self.cse_div_a,
            subject=self.subj_ds,
            teacher=self.cse_teacher_user,
            date=date(2026, 12, 3),
            session_number=1,
            status=AttendanceSession.Status.CONDUCTED,
            is_scheduled=False,
        )
        AttendanceRecord.objects.create(session=s3_unsched, student=self.stud_cse_1, status='ABSENT')

        # Conducted CS302 Session 1: stud1 ABSENT, stud2 PRESENT
        s4_dbms = AttendanceSession.objects.create(
            teaching_assignment=self.ta_dbms,
            class_division=self.cse_div_a,
            subject=self.subj_dbms,
            teacher=self.cse_teacher_user,
            date=date(2026, 12, 4),
            session_number=1,
            status=AttendanceSession.Status.CONDUCTED,
            is_scheduled=True,
        )
        AttendanceRecord.objects.create(session=s4_dbms, student=self.stud_cse_1, status='ABSENT')
        AttendanceRecord.objects.create(session=s4_dbms, student=self.stud_cse_2, status='PRESENT')

        # For stud_cse_1: CS301 = 1/1 (100%), CS302 = 0/1 (0%), Overall = 1/2 (50%)
        summary = get_student_attendance_summary(self.stud_cse_1)
        self.assertEqual(summary['overall']['conducted_sessions'], 2)
        self.assertEqual(summary['overall']['present_sessions'], 1)
        self.assertEqual(summary['overall']['absent_sessions'], 1)
        self.assertEqual(summary['overall']['percentage'], 50.0)

        subj_map = {row['subject'].code: row for row in summary['by_subject']}
        self.assertEqual(subj_map['CS301']['conducted_sessions'], 1)
        self.assertEqual(subj_map['CS301']['percentage'], 100.0)
        self.assertEqual(subj_map['CS302']['conducted_sessions'], 1)
        self.assertEqual(subj_map['CS302']['percentage'], 0.0)

        # Student dashboard renders only own data and blocks teacher/admin views
        self.client.force_login(self.stud_cse_1.user)
        stu_resp = self.client.get(reverse('attendance:student_dashboard'))
        self.assertEqual(stu_resp.status_code, 200)
        self.assertContains(stu_resp, '50.00%')
        self.assertContains(stu_resp, 'CS301')
        self.assertContains(stu_resp, 'CS302')
        self.assertNotContains(stu_resp, '2025CSE002')
        self.assertEqual(self.client.get(reverse('attendance:teacher_dashboard')).status_code, 403)
        self.assertEqual(self.client.get(reverse('attendance:admin_dashboard')).status_code, 403)

    def test_dept_admin_and_main_admin_attendance_monitoring_and_isolation(self):
        # Create 1 CSE conducted session (stud1 PRESENT, stud2 ABSENT -> stud2 at 0% < 75%)
        s_cse = AttendanceSession.objects.create(
            teaching_assignment=self.ta_ds,
            class_division=self.cse_div_a,
            subject=self.subj_ds,
            teacher=self.cse_teacher_user,
            date=date(2026, 12, 5),
            session_number=1,
            status=AttendanceSession.Status.CONDUCTED,
        )
        AttendanceRecord.objects.create(session=s_cse, student=self.stud_cse_1, status='PRESENT')
        AttendanceRecord.objects.create(session=s_cse, student=self.stud_cse_2, status='ABSENT')

        # Create 1 ECE conducted session
        s_ece = AttendanceSession.objects.create(
            teaching_assignment=self.ta_vlsi,
            class_division=self.ece_div_a,
            subject=self.subj_vlsi,
            teacher=self.ece_teacher_user,
            date=date(2026, 12, 5),
            session_number=1,
            status=AttendanceSession.Status.CONDUCTED,
        )
        AttendanceRecord.objects.create(session=s_ece, student=self.stud_ece_1, status='ABSENT')

        # CSE Dept Admin sees CSE session & low attendance student, NOT ECE session
        self.client.force_login(self.cse_admin)
        admin_resp = self.client.get(reverse('attendance:admin_dashboard'))
        self.assertEqual(admin_resp.status_code, 200)
        self.assertContains(admin_resp, 'CS301')
        self.assertContains(admin_resp, '2025CSE002')
        self.assertNotContains(admin_resp, 'EC301')
        self.assertNotContains(admin_resp, '2025ECE001')

        # CSE Dept Admin gets 403 on ECE session detail
        self.assertEqual(
            self.client.get(reverse('attendance:admin_session_detail', args=[s_ece.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('attendance:admin_session_detail', args=[s_cse.pk])).status_code,
            200,
        )

        # Main Admin sees both CSE and ECE sessions across college
        self.client.force_login(self.main_admin)
        main_resp = self.client.get(reverse('attendance:admin_dashboard'))
        self.assertEqual(main_resp.status_code, 200)
        self.assertContains(main_resp, 'CS301')
        self.assertContains(main_resp, 'EC301')

    def test_model_rejects_student_outside_class_division(self):
        s_cse = AttendanceSession.objects.create(
            teaching_assignment=self.ta_ds,
            class_division=self.cse_div_a,
            subject=self.subj_ds,
            teacher=self.cse_teacher_user,
            date=date(2026, 12, 6),
            session_number=1,
            status=AttendanceSession.Status.CONDUCTED,
        )
        with self.assertRaises(ValidationError):
            AttendanceRecord.objects.create(
                session=s_cse,
                student=self.stud_ece_1,
                status=AttendanceRecord.Status.PRESENT,
            )

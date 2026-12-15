from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import ClassDivision, Department, Subject, TeachingAssignment
from apps.accounts.models import RoleAssignment, StudentProfile, TeacherProfile
from apps.results.models import ResultAuditLog, SemesterResult
from apps.results.selectors import get_student_results_summary

User = get_user_model()


class SemesterResultsTests(TestCase):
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

        self.cse_teacher = self._make_teacher('EMP-CSE-01', 'Dr. Kavita Rao', self.dept_cse)
        self.ece_teacher = self._make_teacher('EMP-ECE-01', 'Prof. Suresh Babu', self.dept_ece)

        self.cse_div_a = ClassDivision.objects.create(
            department=self.dept_cse,
            academic_year=2026,
            year_of_study=2,
            semester=4,
            division_name='A',
        )
        self.ece_div_a = ClassDivision.objects.create(
            department=self.dept_ece,
            academic_year=2026,
            year_of_study=2,
            semester=4,
            division_name='A',
        )

        self.subj_ds = Subject.objects.create(
            department=self.dept_cse, code='CS301', name='Data Structures', semester=3
        )
        self.subj_dbms = Subject.objects.create(
            department=self.dept_cse, code='CS302', name='DBMS', semester=3
        )
        self.subj_os = Subject.objects.create(
            department=self.dept_cse, code='CS401', name='Operating Systems', semester=4
        )
        self.subj_vlsi = Subject.objects.create(
            department=self.dept_ece, code='EC401', name='VLSI Design', semester=4
        )

        # Assignments for CSE teacher across 2025 (Sem 3) and 2026 (Sem 4)
        self.ta_ds_2025 = TeachingAssignment.objects.create(
            teacher=self.cse_teacher,
            subject=self.subj_ds,
            class_division=self.cse_div_a,
            academic_year=2025,
            assigned_by=self.cse_admin,
        )
        self.ta_os_2026 = TeachingAssignment.objects.create(
            teacher=self.cse_teacher,
            subject=self.subj_os,
            class_division=self.cse_div_a,
            academic_year=2026,
            assigned_by=self.cse_admin,
        )
        self.ta_vlsi_2026 = TeachingAssignment.objects.create(
            teacher=self.ece_teacher,
            subject=self.subj_vlsi,
            class_division=self.ece_div_a,
            academic_year=2026,
            assigned_by=self.main_admin,
        )

        self.stud_cse_1 = self._make_student('2024CSE001', 'Arjun Menon', self.dept_cse, self.cse_div_a)
        self.stud_cse_2 = self._make_student('2024CSE002', 'Divya Nair', self.dept_cse, self.cse_div_a)
        self.stud_ece_1 = self._make_student('2024ECE001', 'Meera Rao', self.dept_ece, self.ece_div_a)

    def _make_teacher(self, emp_id, name, dept):
        u = User.objects.create_user(
            username=emp_id,
            email=f'{emp_id.lower()}@campusconnect.edu',
            full_name=name,
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=u,
            role=RoleAssignment.Role.TEACHER,
            department=dept,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )
        TeacherProfile.objects.create(
            user=u,
            employee_id=emp_id,
            department=dept,
            designation='Assistant Professor',
            subject_specialization='Core Subjects',
            created_by=self.main_admin,
        )
        return u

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
            admission_year=2024,
            current_year=2,
            semester=4,
            class_division=class_div,
            status=StudentProfile.Status.ACTIVE,
            created_by=self.main_admin,
        )

    def test_teacher_entry_update_audit_trail_and_duplicate_prevention(self):
        self.client.force_login(self.cse_teacher)

        # Initial entry for CS401 (2026, Sem 4)
        resp = self.client.post(
            reverse('results:teacher_enter'),
            {
                'academic_year': '2026',
                'semester': '4',
                'class_division': str(self.cse_div_a.pk),
                'subject': str(self.subj_os.pk),
                'reason': 'Initial Sem 4 valuation',
                f'student_{self.stud_cse_1.pk}': 'FAIL',
                f'student_{self.stud_cse_2.pk}': 'PASS',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(SemesterResult.objects.count(), 2)

        res1 = SemesterResult.objects.get(student=self.stud_cse_1, subject=self.subj_os, semester=4, academic_year=2026)
        self.assertEqual(res1.status, SemesterResult.Status.FAIL)
        initial_log = ResultAuditLog.objects.get(result=res1)
        self.assertIsNone(initial_log.previous_status)
        self.assertEqual(initial_log.new_status, 'FAIL')
        self.assertEqual(initial_log.changed_by, self.cse_teacher)

        # Duplicate record rejected at model level
        with self.assertRaises(ValidationError):
            SemesterResult.objects.create(
                student=self.stud_cse_1,
                subject=self.subj_os,
                class_division=self.cse_div_a,
                semester=4,
                academic_year=2026,
                status='PASS',
                entered_by=self.cse_teacher,
            )

        # Update via UI updates existing record and appends audit log (does not duplicate)
        self.client.post(
            reverse('results:teacher_enter'),
            {
                'academic_year': '2026',
                'semester': '4',
                'class_division': str(self.cse_div_a.pk),
                'subject': str(self.subj_os.pk),
                'reason': 'Revaluation passed',
                f'student_{self.stud_cse_1.pk}': 'PASS',
                f'student_{self.stud_cse_2.pk}': 'PASS',
            },
        )
        self.assertEqual(SemesterResult.objects.count(), 2)
        res1.refresh_from_db()
        self.assertEqual(res1.status, SemesterResult.Status.PASS)

        logs = list(res1.audit_logs.order_by('changed_at', 'pk'))
        self.assertEqual(len(logs), 2)
        self.assertEqual(logs[1].previous_status, 'FAIL')
        self.assertEqual(logs[1].new_status, 'PASS')
        self.assertEqual(logs[1].reason, 'Revaluation passed')

        # Audit page accessible to assigned teacher
        audit_resp = self.client.get(reverse('results:result_audit', args=[res1.pk]))
        self.assertEqual(audit_resp.status_code, 200)
        self.assertContains(audit_resp, 'Revaluation passed')

    def test_teacher_assignment_and_foreign_student_restrictions(self):
        self.client.force_login(self.cse_teacher)

        # Unassigned subject/class in ECE -> 403
        resp = self.client.get(
            reverse('results:teacher_enter'),
            {
                'academic_year': '2026',
                'semester': '4',
                'class_division': str(self.ece_div_a.pk),
                'subject': str(self.subj_vlsi.pk),
            },
        )
        self.assertEqual(resp.status_code, 403)

        # Unassigned academic year for CSE subject -> 403
        wrong_yr = self.client.post(
            reverse('results:teacher_enter'),
            {
                'academic_year': '2024',
                'semester': '4',
                'class_division': str(self.cse_div_a.pk),
                'subject': str(self.subj_os.pk),
                f'student_{self.stud_cse_1.pk}': 'PASS',
            },
        )
        self.assertEqual(wrong_yr.status_code, 403)

        # Foreign student outside selected class -> rejected
        foreign_resp = self.client.post(
            reverse('results:teacher_enter'),
            {
                'academic_year': '2026',
                'semester': '4',
                'class_division': str(self.cse_div_a.pk),
                'subject': str(self.subj_os.pk),
                f'student_{self.stud_cse_1.pk}': 'PASS',
                f'student_{self.stud_ece_1.pk}': 'PASS',
            },
        )
        self.assertEqual(foreign_resp.status_code, 200)
        self.assertContains(foreign_resp, 'outside the selected class')
        self.assertFalse(SemesterResult.objects.filter(student=self.stud_ece_1).exists())

    def test_semester_and_academic_year_supply_count_never_combined_and_student_privacy(self):
        # 2025 Sem 3: stud_cse_1 fails 2 subjects (CS301, CS302)
        SemesterResult.objects.create(
            student=self.stud_cse_1,
            subject=self.subj_ds,
            class_division=self.cse_div_a,
            semester=3,
            academic_year=2025,
            status='FAIL',
            entered_by=self.cse_teacher,
        )
        SemesterResult.objects.create(
            student=self.stud_cse_1,
            subject=self.subj_dbms,
            class_division=self.cse_div_a,
            semester=3,
            academic_year=2025,
            status='FAIL',
            entered_by=self.cse_teacher,
        )
        # 2026 Sem 4: stud_cse_1 fails 1 subject (CS401)
        SemesterResult.objects.create(
            student=self.stud_cse_1,
            subject=self.subj_os,
            class_division=self.cse_div_a,
            semester=4,
            academic_year=2026,
            status='FAIL',
            entered_by=self.cse_teacher,
        )
        # Another student's result (must never leak to stud_cse_1)
        SemesterResult.objects.create(
            student=self.stud_cse_2,
            subject=self.subj_os,
            class_division=self.cse_div_a,
            semester=4,
            academic_year=2026,
            status='PASS',
            entered_by=self.cse_teacher,
        )

        # Verify separate supply counts per (academic_year, semester)
        all_summary = get_student_results_summary(self.stud_cse_1)
        groups = {(g['academic_year'], g['semester']): g for g in all_summary['semester_groups']}
        self.assertEqual(groups[(2025, 3)]['total_subjects'], 2)
        self.assertEqual(groups[(2025, 3)]['supply_count'], 2)
        self.assertEqual(groups[(2026, 4)]['total_subjects'], 1)
        self.assertEqual(groups[(2026, 4)]['supply_count'], 1)

        # Student dashboard UI for Sem 4 (2026) shows Supply Count: 1 (NOT 3!)
        self.client.force_login(self.stud_cse_1.user)
        sem4_resp = self.client.get(
            reverse('results:student_dashboard'),
            {'academic_year': '2026', 'semester': '4'},
        )
        self.assertEqual(sem4_resp.status_code, 200)
        self.assertContains(sem4_resp, 'Supply Count: 1')
        self.assertNotContains(sem4_resp, '2024CSE002')

        # Student blocked from teacher/admin/audit views
        self.assertEqual(self.client.get(reverse('results:teacher_dashboard')).status_code, 403)
        self.assertEqual(self.client.get(reverse('results:admin_dashboard')).status_code, 403)

    def test_department_admin_isolation_and_main_admin_access(self):
        r_cse = SemesterResult.objects.create(
            student=self.stud_cse_1,
            subject=self.subj_os,
            class_division=self.cse_div_a,
            semester=4,
            academic_year=2026,
            status='PASS',
            entered_by=self.cse_teacher,
        )
        r_ece = SemesterResult.objects.create(
            student=self.stud_ece_1,
            subject=self.subj_vlsi,
            class_division=self.ece_div_a,
            semester=4,
            academic_year=2026,
            status='FAIL',
            entered_by=self.ece_teacher,
        )

        # CSE Dept Admin sees CSE only, and gets 403 on ECE audit log
        self.client.force_login(self.cse_admin)
        dept_resp = self.client.get(reverse('results:admin_dashboard'))
        self.assertEqual(dept_resp.status_code, 200)
        self.assertContains(dept_resp, 'CS401')
        self.assertNotContains(dept_resp, 'EC401')

        # Filter by class, division, subject, semester and academic_year
        filtered_resp = self.client.get(
            reverse('results:admin_dashboard'),
            {
                'class_division': str(self.cse_div_a.pk),
                'division': 'A',
                'subject': str(self.subj_os.pk),
                'semester': '4',
                'academic_year': '2026',
            },
        )
        self.assertEqual(filtered_resp.status_code, 200)
        self.assertContains(filtered_resp, 'CS401')
        no_div_b = self.client.get(reverse('results:admin_dashboard'), {'division': 'B'})
        self.assertNotContains(no_div_b, '2024CSE001')

        self.assertEqual(self.client.get(reverse('results:result_audit', args=[r_ece.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('results:result_audit', args=[r_cse.pk])).status_code, 200)

        # Main Admin sees both CSE and ECE across the college
        self.client.force_login(self.main_admin)
        main_resp = self.client.get(reverse('results:admin_dashboard'))
        self.assertEqual(main_resp.status_code, 200)
        self.assertContains(main_resp, 'CS401')
        self.assertContains(main_resp, 'EC401')

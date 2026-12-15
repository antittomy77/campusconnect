from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import ClassDivision, Department
from apps.accounts.models import RoleAssignment, SecurityAuditLog, StudentProfile, TeacherProfile

User = get_user_model()


class DepartmentManagementTests(TestCase):
    def setUp(self):
        self.main_admin = User.objects.create_superuser(
            username='mainadmin',
            email='mainadmin@campusconnect.edu',
            full_name='Main Administrator',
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

    def test_department_crud_and_toggle(self):
        self.client.force_login(self.main_admin)

        create_resp = self.client.post(
            reverse('academics:department_create'),
            {
                'code': 'me',
                'name': 'Mechanical Engineering',
                'description': 'Core mechanical department',
                'is_active': 'on',
            },
        )
        self.assertRedirects(create_resp, reverse('academics:department_list'))
        dept = Department.objects.get(code='ME')
        self.assertTrue(dept.is_active)

        edit_resp = self.client.post(
            reverse('academics:department_edit', args=[dept.pk]),
            {
                'code': 'ME',
                'name': 'Mechanical & Automation Engineering',
                'description': 'Updated description',
                'is_active': 'on',
            },
        )
        self.assertRedirects(edit_resp, reverse('academics:department_list'))
        dept.refresh_from_db()
        self.assertEqual(dept.name, 'Mechanical & Automation Engineering')

        toggle_resp = self.client.post(
            reverse('academics:department_toggle', args=[dept.pk])
        )
        self.assertRedirects(toggle_resp, reverse('academics:department_list'))
        dept.refresh_from_db()
        self.assertFalse(dept.is_active)


class StudentManagementTests(TestCase):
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

        # Dept Admin for CSE who also holds Teacher role (multi-role user)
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
        RoleAssignment.objects.create(
            user=self.cse_admin,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )

        # Teacher-only user (should NOT manage students)
        self.teacher_only = User.objects.create_user(
            username='teacher_cse',
            email='teacher.cse@campusconnect.edu',
            full_name='Prof. Kiran',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=self.teacher_only,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.cse_admin,
            approved_at=timezone.now(),
        )

        # Pre-seed one ECE student
        self.ece_div = ClassDivision.objects.create(
            department=self.dept_ece,
            academic_year=timezone.now().year,
            year_of_study=2,
            semester=3,
            division_name='A',
        )
        self.ece_student_user = User.objects.create_user(
            username='2025ECE010',
            email='ece010@campusconnect.edu',
            full_name='Meera Krishnan',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=self.ece_student_user,
            role=RoleAssignment.Role.STUDENT,
            department=self.dept_ece,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )
        self.ece_student = StudentProfile.objects.create(
            user=self.ece_student_user,
            register_number='2025ECE010',
            department=self.dept_ece,
            admission_year=2025,
            current_year=2,
            semester=3,
            class_division=self.ece_div,
            status=StudentProfile.Status.ACTIVE,
            created_by=self.main_admin,
        )

    def test_dept_admin_creates_searches_edits_and_toggles_own_department_student(self):
        self.client.force_login(self.cse_admin)

        # Create CSE student with immediate password
        resp = self.client.post(
            reverse('academics:student_create'),
            {
                'register_number': '2026cse001',
                'full_name': 'Arjun Menon',
                'email': 'arjun.menon@campusconnect.edu',
                'phone': '9876543210',
                'department': self.dept_cse.pk,
                'admission_year': 2026,
                'current_year': 1,
                'semester': 1,
                'division_name': 'a',
                'activation_mode': 'PASSWORD',
                'password': 'StudPass!2026',
            },
        )
        self.assertEqual(resp.status_code, 200)
        cse_student = StudentProfile.objects.get(register_number='2026CSE001')
        self.assertEqual(cse_student.department, self.dept_cse)
        self.assertEqual(cse_student.class_division.division_name, 'A')
        self.assertTrue(cse_student.user.has_role(RoleAssignment.Role.STUDENT, self.dept_cse))
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                action='STUDENT_CREATED', target_id=str(cse_student.pk)
            ).exists()
        )

        # Dept Admin list shows CSE student, NOT ECE student
        list_resp = self.client.get(reverse('academics:student_list'))
        self.assertContains(list_resp, '2026CSE001')
        self.assertNotContains(list_resp, '2025ECE010')

        # Search by name and register number
        by_name = self.client.get(reverse('academics:student_list'), {'q': 'Arjun'})
        self.assertContains(by_name, '2026CSE001')
        by_reg = self.client.get(reverse('academics:student_list'), {'q': '2026CSE'})
        self.assertContains(by_reg, 'Arjun Menon')
        no_match = self.client.get(reverse('academics:student_list'), {'q': 'Meera'})
        self.assertNotContains(no_match, '2025ECE010')

        # Edit student (and test year/semester validation first)
        bad_edit = self.client.post(
            reverse('academics:student_edit', args=[cse_student.pk]),
            {
                'register_number': '2026CSE001',
                'full_name': 'Arjun R Menon',
                'email': 'arjun.menon@campusconnect.edu',
                'phone': '',
                'department': self.dept_cse.pk,
                'admission_year': 2026,
                'current_year': 2,
                'semester': 1,  # invalid for Year 2
                'division_name': 'B',
                'status': StudentProfile.Status.ACTIVE,
            },
        )
        self.assertEqual(bad_edit.status_code, 200)
        self.assertContains(bad_edit, 'does not match Year 2')

        good_edit = self.client.post(
            reverse('academics:student_edit', args=[cse_student.pk]),
            {
                'register_number': '2026CSE001',
                'full_name': 'Arjun R Menon',
                'email': 'arjun.menon@campusconnect.edu',
                'phone': '9999988888',
                'department': self.dept_cse.pk,
                'admission_year': 2026,
                'current_year': 2,
                'semester': 3,
                'division_name': 'B',
                'status': StudentProfile.Status.ACTIVE,
            },
        )
        self.assertRedirects(good_edit, reverse('academics:student_list'))
        cse_student.refresh_from_db()
        self.assertEqual(cse_student.user.full_name, 'Arjun R Menon')
        self.assertEqual(cse_student.current_year, 2)
        self.assertEqual(cse_student.semester, 3)
        self.assertEqual(cse_student.class_division.division_name, 'B')

        # Deactivate blocks student login; reactivate allows login again
        self.client.post(reverse('academics:student_toggle', args=[cse_student.pk]))
        cse_student.refresh_from_db()
        self.assertFalse(cse_student.is_account_active)

        self.client.post(reverse('accounts:logout'))
        blocked_login = self.client.post(
            reverse('accounts:login'),
            {'identifier': '2026CSE001', 'password': 'StudPass!2026'},
        )
        self.assertEqual(blocked_login.status_code, 200)
        self.assertContains(blocked_login, 'not active')

        self.client.force_login(self.cse_admin)
        self.client.post(reverse('academics:student_toggle', args=[cse_student.pk]))
        cse_student.refresh_from_db()
        self.assertTrue(cse_student.is_account_active)

    def test_department_isolation_and_role_permissions(self):
        # CSE Dept Admin cannot create a student in ECE
        self.client.force_login(self.cse_admin)
        cross_create = self.client.post(
            reverse('academics:student_create'),
            {
                'register_number': '2026ECE999',
                'full_name': 'Unauthorized Cross Dept',
                'email': 'cross@campusconnect.edu',
                'department': self.dept_ece.pk,
                'admission_year': 2026,
                'current_year': 1,
                'semester': 1,
                'division_name': 'A',
                'activation_mode': 'PASSWORD',
                'password': 'StudPass!2026',
            },
        )
        self.assertEqual(cross_create.status_code, 200)
        self.assertFalse(StudentProfile.objects.filter(register_number='2026ECE999').exists())

        # CSE Dept Admin gets 403 editing or toggling ECE student
        self.assertEqual(
            self.client.get(reverse('academics:student_edit', args=[self.ece_student.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('academics:student_toggle', args=[self.ece_student.pk])).status_code,
            403,
        )

        # Teacher-only user gets 403 on student management
        self.client.force_login(self.teacher_only)
        for url_name, args in [
            ('academics:student_list', []),
            ('academics:student_create', []),
            ('academics:student_edit', [self.ece_student.pk]),
        ]:
            self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 403)

        # Student user gets 403 on student management
        self.client.force_login(self.ece_student_user)
        self.assertEqual(self.client.get(reverse('academics:student_list')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('academics:student_edit', args=[self.ece_student.pk])).status_code,
            403,
        )

    def test_main_admin_can_manage_students_across_all_departments(self):
        self.client.force_login(self.main_admin)
        list_resp = self.client.get(reverse('academics:student_list'))
        self.assertContains(list_resp, '2025ECE010')

        edit_resp = self.client.post(
            reverse('academics:student_edit', args=[self.ece_student.pk]),
            {
                'register_number': '2025ECE010',
                'full_name': 'Meera K Nair',
                'email': 'ece010@campusconnect.edu',
                'phone': '',
                'department': self.dept_ece.pk,
                'admission_year': 2025,
                'current_year': 2,
                'semester': 4,
                'division_name': 'A',
                'status': StudentProfile.Status.ACTIVE,
            },
        )
        self.assertRedirects(edit_resp, reverse('academics:student_list'))
        self.ece_student.refresh_from_db()
        self.assertEqual(self.ece_student.semester, 4)

    def test_student_dashboard_displays_own_details_and_module_links(self):
        self.client.force_login(self.ece_student_user)
        resp = self.client.get(reverse('dashboard:student'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Meera Krishnan')
        self.assertContains(resp, '2025ECE010')
        self.assertContains(resp, 'ECE - Electronics')
        self.assertContains(resp, 'Semester 3')
        self.assertContains(resp, 'Division A')

        for slug in ['attendance', 'results', 'timetable', 'events', 'complaints', 'lost-and-found']:
            mod_resp = self.client.get(reverse('dashboard:student_module', args=[slug]))
            self.assertEqual(mod_resp.status_code, 200)
            self.assertContains(mod_resp, 'Module Pending Implementation')

        # Non-student cannot access student module pages
        self.client.force_login(self.cse_admin)
        self.assertEqual(
            self.client.get(reverse('dashboard:student_module', args=['attendance'])).status_code,
            403,
        )


class TeacherManagementTests(TestCase):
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

        # Dept Admin for CSE (also holds Teacher role)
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
        RoleAssignment.objects.create(
            user=self.cse_admin,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )

        # Existing ECE teacher
        self.ece_teacher_user = User.objects.create_user(
            username='EMP-ECE-01',
            email='suresh.ece@campusconnect.edu',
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
        self.ece_teacher = TeacherProfile.objects.create(
            user=self.ece_teacher_user,
            employee_id='EMP-ECE-01',
            department=self.dept_ece,
            designation='Associate Professor',
            subject_specialization='VLSI Design, Digital Electronics',
            status=TeacherProfile.Status.ACTIVE,
            created_by=self.main_admin,
        )

        # Student user for permission denial tests
        self.student_user = User.objects.create_user(
            username='2026CSE050',
            email='stud50@campusconnect.edu',
            full_name='Riya Sharma',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=self.student_user,
            role=RoleAssignment.Role.STUDENT,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.cse_admin,
            approved_at=timezone.now(),
        )

    def test_dept_admin_creates_searches_edits_and_toggles_own_department_teacher(self):
        self.client.force_login(self.cse_admin)

        create_resp = self.client.post(
            reverse('academics:teacher_create'),
            {
                'employee_id': 'emp-cse-01',
                'full_name': 'Dr. Kavita Rao',
                'email': 'kavita.rao@campusconnect.edu',
                'phone': '9876501234',
                'department': self.dept_cse.pk,
                'designation': 'Assistant Professor',
                'subject_specialization': 'Data Structures, DBMS',
                'activation_mode': 'PASSWORD',
                'password': 'TeachPass!2026',
            },
        )
        self.assertEqual(create_resp.status_code, 200)
        cse_teacher = TeacherProfile.objects.get(employee_id='EMP-CSE-01')
        self.assertEqual(cse_teacher.department, self.dept_cse)
        self.assertTrue(cse_teacher.user.has_role(RoleAssignment.Role.TEACHER, self.dept_cse))
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                action='TEACHER_CREATED', target_id=str(cse_teacher.pk)
            ).exists()
        )

        # Dept Admin sees own department teacher, NOT ECE teacher
        list_resp = self.client.get(reverse('academics:teacher_list'))
        self.assertContains(list_resp, 'EMP-CSE-01')
        self.assertNotContains(list_resp, 'EMP-ECE-01')

        # Search by name and by email
        by_name = self.client.get(reverse('academics:teacher_list'), {'q': 'Kavita'})
        self.assertContains(by_name, 'EMP-CSE-01')
        by_email = self.client.get(reverse('academics:teacher_list'), {'q': 'kavita.rao@campusconnect'})
        self.assertContains(by_email, 'Dr. Kavita Rao')
        cross_search = self.client.get(reverse('academics:teacher_list'), {'q': 'Suresh'})
        self.assertNotContains(cross_search, 'EMP-ECE-01')

        # Edit teacher details
        edit_resp = self.client.post(
            reverse('academics:teacher_edit', args=[cse_teacher.pk]),
            {
                'employee_id': 'EMP-CSE-01',
                'full_name': 'Dr. Kavita R. Rao',
                'email': 'kavita.rao@campusconnect.edu',
                'phone': '9876509999',
                'department': self.dept_cse.pk,
                'designation': 'Professor',
                'subject_specialization': 'Algorithms, Distributed Systems',
                'status': TeacherProfile.Status.ACTIVE,
            },
        )
        self.assertRedirects(edit_resp, reverse('academics:teacher_list'))
        cse_teacher.refresh_from_db()
        self.assertEqual(cse_teacher.user.full_name, 'Dr. Kavita R. Rao')
        self.assertEqual(cse_teacher.designation, 'Professor')
        self.assertEqual(cse_teacher.subject_specialization, 'Algorithms, Distributed Systems')

        # Deactivate blocks login; reactivate restores login
        self.client.post(reverse('academics:teacher_toggle', args=[cse_teacher.pk]))
        cse_teacher.refresh_from_db()
        self.assertFalse(cse_teacher.is_account_active)

        self.client.post(reverse('accounts:logout'))
        blocked_login = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'kavita.rao@campusconnect.edu', 'password': 'TeachPass!2026'},
        )
        self.assertEqual(blocked_login.status_code, 200)
        self.assertContains(blocked_login, 'not active')

        self.client.force_login(self.cse_admin)
        self.client.post(reverse('academics:teacher_toggle', args=[cse_teacher.pk]))
        cse_teacher.refresh_from_db()
        self.assertTrue(cse_teacher.is_account_active)

    def test_department_isolation_and_teacher_permissions(self):
        # CSE Dept Admin cannot create a teacher in ECE
        self.client.force_login(self.cse_admin)
        cross_create = self.client.post(
            reverse('academics:teacher_create'),
            {
                'employee_id': 'EMP-ECE-99',
                'full_name': 'Cross Dept Teacher',
                'email': 'cross.teach@campusconnect.edu',
                'department': self.dept_ece.pk,
                'designation': 'Lecturer',
                'subject_specialization': 'Signals',
                'activation_mode': 'PASSWORD',
                'password': 'TeachPass!2026',
            },
        )
        self.assertEqual(cross_create.status_code, 200)
        self.assertFalse(TeacherProfile.objects.filter(employee_id='EMP-ECE-99').exists())

        # CSE Dept Admin gets 403 editing or toggling ECE teacher
        self.assertEqual(
            self.client.get(reverse('academics:teacher_edit', args=[self.ece_teacher.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('academics:teacher_toggle', args=[self.ece_teacher.pk])).status_code,
            403,
        )

        # Teacher-only user gets 403 on teacher management
        self.client.force_login(self.ece_teacher_user)
        for url_name, args in [
            ('academics:teacher_list', []),
            ('academics:teacher_create', []),
            ('academics:teacher_edit', [self.ece_teacher.pk]),
        ]:
            self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, 403)

        # Student user gets 403 on teacher management
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('academics:teacher_list')).status_code, 403)

    def test_main_admin_can_manage_and_filter_teachers_across_all_departments(self):
        self.client.force_login(self.main_admin)

        # Create teacher in CSE as Main Admin
        self.client.post(
            reverse('academics:teacher_create'),
            {
                'employee_id': 'EMP-CSE-02',
                'full_name': 'Prof. Vivek Menon',
                'email': 'vivek.cse@campusconnect.edu',
                'department': self.dept_cse.pk,
                'designation': 'Assistant Professor',
                'subject_specialization': 'Operating Systems',
                'activation_mode': 'PASSWORD',
                'password': 'TeachPass!2026',
            },
        )

        # Unfiltered shows both CSE and ECE
        all_resp = self.client.get(reverse('academics:teacher_list'))
        self.assertContains(all_resp, 'EMP-CSE-02')
        self.assertContains(all_resp, 'EMP-ECE-01')

        # Filter by ECE shows only ECE
        ece_resp = self.client.get(reverse('academics:teacher_list'), {'department': self.dept_ece.pk})
        self.assertContains(ece_resp, 'EMP-ECE-01')
        self.assertNotContains(ece_resp, 'EMP-CSE-02')

        # Main Admin can edit ECE teacher
        edit_resp = self.client.post(
            reverse('academics:teacher_edit', args=[self.ece_teacher.pk]),
            {
                'employee_id': 'EMP-ECE-01',
                'full_name': 'Dr. Suresh Babu',
                'email': 'suresh.ece@campusconnect.edu',
                'phone': '',
                'department': self.dept_ece.pk,
                'designation': 'Professor',
                'subject_specialization': 'VLSI Design',
                'status': TeacherProfile.Status.ACTIVE,
            },
        )
        self.assertRedirects(edit_resp, reverse('academics:teacher_list'))
        self.ece_teacher.refresh_from_db()
        self.assertEqual(self.ece_teacher.designation, 'Professor')

    def test_teacher_dashboard_displays_own_details_and_module_links(self):
        self.client.force_login(self.ece_teacher_user)
        resp = self.client.get(reverse('dashboard:teacher'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Prof. Suresh Babu')
        self.assertContains(resp, 'EMP-ECE-01')
        self.assertContains(resp, 'ECE - Electronics')
        self.assertContains(resp, 'Associate Professor')
        self.assertContains(resp, 'VLSI Design, Digital Electronics')

        for slug in ['attendance', 'timetable', 'results', 'events', 'complaints']:
            mod_resp = self.client.get(reverse('dashboard:teacher_module', args=[slug]))
            self.assertEqual(mod_resp.status_code, 200)
            self.assertContains(mod_resp, 'Module Pending Implementation')

        # Student cannot access teacher dashboard or teacher modules
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('dashboard:teacher')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('dashboard:teacher_module', args=['attendance'])).status_code,
            403,
        )

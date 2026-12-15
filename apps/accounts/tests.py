from io import StringIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import ClassDivision, Department
from apps.accounts.models import RoleAssignment, SecurityAuditLog, StudentProfile, TeacherProfile

User = get_user_model()


class FoundationAuthAndPermissionTests(TestCase):
    def setUp(self):
        self.dept_cse = Department.objects.create(code='CSE', name='Computer Science')
        self.dept_ece = Department.objects.create(code='ECE', name='Electronics')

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

        self.dept_admin_teacher = User.objects.create_user(
            username='hod_cse',
            email='hod.cse@campusconnect.edu',
            full_name='Dr. Priya Nair',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.ra_dept_admin = RoleAssignment.objects.create(
            user=self.dept_admin_teacher,
            role=RoleAssignment.Role.DEPT_ADMIN,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )
        self.ra_teacher = RoleAssignment.objects.create(
            user=self.dept_admin_teacher,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )

        self.student_user = User.objects.create_user(
            username='2026CSE001',
            email='student1@campusconnect.edu',
            full_name='Arjun Menon',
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
            approved_by=self.dept_admin_teacher,
            approved_at=timezone.now(),
        )

        self.pending_user = User.objects.create_user(
            username='pending_teacher',
            email='pending@campusconnect.edu',
            full_name='Pending Teacher',
            password='StrongPass!2026',
            is_active=True,
            is_activated=False,
            account_status=User.AccountStatus.PENDING,
        )
        RoleAssignment.objects.create(
            user=self.pending_user,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_ece,
            status=RoleAssignment.Status.PENDING,
        )

    def test_role_assignment_validation_rules(self):
        # MAIN_ADMIN cannot have a department
        with self.assertRaises(ValidationError):
            RoleAssignment.objects.create(
                user=self.main_admin,
                role=RoleAssignment.Role.MAIN_ADMIN,
                department=self.dept_cse,
                status=RoleAssignment.Status.APPROVED,
            )

        # DEPT_ADMIN must have a department
        with self.assertRaises(ValidationError):
            RoleAssignment.objects.create(
                user=self.dept_admin_teacher,
                role=RoleAssignment.Role.DEPT_ADMIN,
                department=None,
                status=RoleAssignment.Status.APPROVED,
            )

        # Student cannot be assigned TEACHER role
        with self.assertRaises(ValidationError):
            RoleAssignment.objects.create(
                user=self.student_user,
                role=RoleAssignment.Role.TEACHER,
                department=self.dept_cse,
                status=RoleAssignment.Status.APPROVED,
            )

    def test_create_main_admin_management_command(self):
        out = StringIO()
        call_command(
            'create_main_admin',
            username='secondadmin',
            email='second@campusconnect.edu',
            full_name='Second Admin',
            password='AnotherStrongPass!99',
            stdout=out,
        )
        created = User.objects.get(username='secondadmin')
        self.assertTrue(created.can_authenticate_portal())
        self.assertTrue(created.is_main_admin)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                actor=created, action='MAIN_ADMIN_CREATED'
            ).exists()
        )

        # Weak password rejected
        with self.assertRaises(CommandError):
            call_command(
                'create_main_admin',
                username='weakadmin',
                email='weak@campusconnect.edu',
                full_name='Weak Admin',
                password='123',
            )

    def test_login_by_username_and_email_and_role_redirection(self):
        # Single-role Main Admin redirects to main_admin dashboard
        resp = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'mainadmin@campusconnect.edu', 'password': 'StrongPass!2026'},
        )
        self.assertRedirects(resp, reverse('dashboard:main_admin'))
        self.client.post(reverse('accounts:logout'))

        # Single-role Student redirects to student dashboard
        resp = self.client.post(
            reverse('accounts:login'),
            {'identifier': '2026CSE001', 'password': 'StrongPass!2026'},
        )
        self.assertRedirects(resp, reverse('dashboard:student'))
        self.client.post(reverse('accounts:logout'))

        # Multi-role Dept Admin + Teacher redirects to multi-role hub
        resp = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'hod_cse', 'password': 'StrongPass!2026'},
        )
        self.assertRedirects(resp, reverse('dashboard:home'))
        hub = self.client.get(reverse('dashboard:home'))
        self.assertContains(hub, 'Department Administrator')
        self.assertContains(hub, 'Teacher')

    def test_multi_role_user_can_access_both_workspaces_and_switch(self):
        self.client.force_login(self.dept_admin_teacher)

        dept_resp = self.client.get(reverse('dashboard:dept_admin'))
        self.assertEqual(dept_resp.status_code, 200)

        teacher_resp = self.client.get(reverse('dashboard:teacher'))
        self.assertEqual(teacher_resp.status_code, 200)

        switch_resp = self.client.post(
            reverse('accounts:switch_role'),
            {'role_assignment_id': self.ra_teacher.pk},
        )
        self.assertRedirects(switch_resp, reverse('dashboard:teacher'))

    def test_pending_user_cannot_login(self):
        resp = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'pending_teacher', 'password': 'StrongPass!2026'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'not active or pending')

    def test_backend_permission_enforcement_blocks_unauthorized_roles(self):
        self.client.force_login(self.student_user)
        for url_name in [
            'dashboard:main_admin',
            'dashboard:dept_admin',
            'dashboard:teacher',
            'academics:department_list',
            'accounts:manage_roles',
            'accounts:audit_logs',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 403, f'Expected 403 for student on {url_name}')

        self.client.force_login(self.dept_admin_teacher)
        for url_name in [
            'dashboard:main_admin',
            'academics:department_list',
            'accounts:manage_roles',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 403, f'Expected 403 for dept_admin on {url_name}')

    def test_main_admin_can_create_dept_admin_with_activation_link_and_teacher_role(self):
        self.client.force_login(self.main_admin)
        resp = self.client.post(
            reverse('accounts:create_dept_admin'),
            {
                'username': 'hod_ece',
                'email': 'hod.ece@campusconnect.edu',
                'full_name': 'Dr. Ravi Kumar',
                'phone': '9876543210',
                'department': self.dept_ece.pk,
                'also_assign_teacher': 'on',
                'activation_mode': 'LINK',
            },
        )
        self.assertEqual(resp.status_code, 200)
        new_user = User.objects.get(username='hod_ece')
        self.assertFalse(new_user.can_authenticate_portal())
        self.assertTrue(new_user.has_role(RoleAssignment.Role.DEPT_ADMIN, self.dept_ece))
        self.assertTrue(new_user.has_role(RoleAssignment.Role.TEACHER, self.dept_ece))

        # Extract activation URL from response context and activate
        activation_url = resp.context['activation_url']
        self.assertIsNotNone(activation_url)
        self.client.post(reverse('accounts:logout'))

        path = activation_url.split('http://testserver')[-1]
        act_resp = self.client.post(
            path,
            {
                'new_password1': 'ActivatedPass!2026',
                'new_password2': 'ActivatedPass!2026',
            },
        )
        self.assertRedirects(act_resp, reverse('accounts:login'))
        new_user.refresh_from_db()
        self.assertTrue(new_user.can_authenticate_portal())


class AdministrationHierarchyTests(TestCase):
    def setUp(self):
        self.dept_cse = Department.objects.create(code='CSE', name='Computer Science')
        self.dept_ece = Department.objects.create(code='ECE', name='Electronics')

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

        self.ece_admin = User.objects.create_user(
            username='hod_ece',
            email='hod.ece@campusconnect.edu',
            full_name='Dr. Ravi Kumar',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=self.ece_admin,
            role=RoleAssignment.Role.DEPT_ADMIN,
            department=self.dept_ece,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.main_admin,
            approved_at=timezone.now(),
        )

        self.student_user = User.objects.create_user(
            username='2026CSE010',
            email='stud10@campusconnect.edu',
            full_name='Neha Verma',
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

    def test_teacher_account_request_approval_and_department_isolation(self):
        # Prospective teacher submits account request for ECE
        req_resp = self.client.post(
            reverse('accounts:register_teacher'),
            {
                'employee_id': 'EMP-ECE-10',
                'full_name': 'Prof. Ananya Iyer',
                'email': 'ananya.ece@campusconnect.edu',
                'phone': '9876543210',
                'department': self.dept_ece.pk,
                'designation': 'Assistant Professor',
                'subject_specialization': 'Embedded Systems',
                'password': 'TeachReq!2026',
                'confirm_password': 'TeachReq!2026',
            },
        )
        self.assertRedirects(req_resp, reverse('accounts:login'))
        ra = RoleAssignment.objects.get(user__username='EMP-ECE-10', role=RoleAssignment.Role.TEACHER)
        self.assertEqual(ra.status, RoleAssignment.Status.PENDING)
        self.assertEqual(ra.user.teacher_profile.status, TeacherProfile.Status.INACTIVE)

        # Duplicate request rejected
        dup_resp = self.client.post(
            reverse('accounts:register_teacher'),
            {
                'employee_id': 'EMP-ECE-10',
                'full_name': 'Prof. Ananya Iyer',
                'email': 'ananya.ece@campusconnect.edu',
                'department': self.dept_ece.pk,
                'designation': 'Assistant Professor',
                'subject_specialization': 'Embedded Systems',
                'password': 'TeachReq!2026',
                'confirm_password': 'TeachReq!2026',
            },
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'already exists')

        # Pending teacher cannot sign in yet
        login_fail = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'EMP-ECE-10', 'password': 'TeachReq!2026'},
        )
        self.assertEqual(login_fail.status_code, 200)
        self.assertContains(login_fail, 'not active or pending')

        # CSE Dept Admin CANNOT view ECE request in queue or approve/reject it (403)
        self.client.force_login(self.cse_admin)
        cse_queue = self.client.get(reverse('accounts:dept_teacher_requests'))
        self.assertNotContains(cse_queue, 'EMP-ECE-10')
        self.assertEqual(
            self.client.post(reverse('accounts:dept_approve_teacher_request', args=[ra.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('accounts:dept_reject_teacher_request', args=[ra.pk])).status_code,
            403,
        )

        # ECE Dept Admin sees and approves ECE teacher request
        self.client.force_login(self.ece_admin)
        ece_queue = self.client.get(reverse('accounts:dept_teacher_requests'))
        self.assertContains(ece_queue, 'EMP-ECE-10')
        app_resp = self.client.post(reverse('accounts:dept_approve_teacher_request', args=[ra.pk]))
        self.assertRedirects(app_resp, reverse('accounts:dept_teacher_requests'))

        ra.refresh_from_db()
        self.assertEqual(ra.status, RoleAssignment.Status.APPROVED)
        self.assertEqual(ra.approved_by, self.ece_admin)
        self.assertIsNotNone(ra.approved_at)
        self.assertEqual(ra.user.teacher_profile.status, TeacherProfile.Status.ACTIVE)

        # Approved teacher can now log in and reach Teacher Dashboard
        self.client.post(reverse('accounts:logout'))
        login_ok = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'EMP-ECE-10', 'password': 'TeachReq!2026'},
        )
        self.assertRedirects(login_ok, reverse('dashboard:teacher'))

    def test_dept_admin_request_approval_and_rejection_by_main_admin_only(self):
        # Submit Dept Admin request for CSE
        self.client.post(
            reverse('accounts:register_dept_admin'),
            {
                'username': 'hod_cse_new',
                'full_name': 'Dr. Vikram Seth',
                'email': 'vikram.cse@campusconnect.edu',
                'department': self.dept_cse.pk,
                'password': 'AdminReq!2026',
                'confirm_password': 'AdminReq!2026',
            },
        )
        ra = RoleAssignment.objects.get(user__username='hod_cse_new', role=RoleAssignment.Role.DEPT_ADMIN)
        self.assertEqual(ra.status, RoleAssignment.Status.PENDING)

        # Existing Dept Admin CANNOT approve or reject Dept Admin requests (403)
        self.client.force_login(self.cse_admin)
        self.assertEqual(self.client.post(reverse('accounts:approve_role', args=[ra.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('accounts:reject_role', args=[ra.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('accounts:dept_approve_teacher_request', args=[ra.pk])).status_code,
            403,
        )

        # Main Admin sees request on dashboard and approves it
        self.client.force_login(self.main_admin)
        main_dash = self.client.get(reverse('dashboard:main_admin'))
        self.assertContains(main_dash, 'hod_cse_new')

        self.client.post(reverse('accounts:approve_role', args=[ra.pk]))
        ra.refresh_from_db()
        self.assertEqual(ra.status, RoleAssignment.Status.APPROVED)
        self.assertEqual(ra.approved_by, self.main_admin)
        self.assertTrue(ra.user.can_authenticate_portal())

        # Rejection test for another request (sign out first since register_teacher is for unauthenticated applicants)
        self.client.post(reverse('accounts:logout'))
        self.client.post(
            reverse('accounts:register_teacher'),
            {
                'employee_id': 'EMP-CSE-99',
                'full_name': 'Rejected Applicant',
                'email': 'rejected@campusconnect.edu',
                'department': self.dept_cse.pk,
                'designation': 'Lecturer',
                'subject_specialization': 'Math',
                'password': 'TeachReq!2026',
                'confirm_password': 'TeachReq!2026',
            },
        )
        rej_ra = RoleAssignment.objects.get(user__username='EMP-CSE-99')
        self.client.force_login(self.cse_admin)
        self.client.post(reverse('accounts:dept_reject_teacher_request', args=[rej_ra.pk]))
        rej_ra.refresh_from_db()
        self.assertEqual(rej_ra.status, RoleAssignment.Status.REJECTED)
        self.assertEqual(rej_ra.approved_by, self.cse_admin)
        self.assertFalse(rej_ra.user.can_authenticate_portal())

    def test_staff_multi_role_request_and_unauthorized_role_assignment_blocked(self):
        # CSE Dept Admin requests TEACHER role in CSE on the same account
        self.client.force_login(self.cse_admin)
        req_resp = self.client.post(
            reverse('accounts:request_staff_role'),
            {'role': RoleAssignment.Role.TEACHER, 'department': self.dept_cse.pk},
        )
        self.assertRedirects(req_resp, reverse('accounts:request_staff_role'))

        # Duplicate request for same (user, role, department) is prevented
        dup_resp = self.client.post(
            reverse('accounts:request_staff_role'),
            {'role': RoleAssignment.Role.TEACHER, 'department': self.dept_cse.pk},
            follow=True,
        )
        self.assertContains(dup_resp, 'already exists')
        self.assertEqual(
            RoleAssignment.objects.filter(
                user=self.cse_admin, role=RoleAssignment.Role.TEACHER, department=self.dept_cse
            ).count(),
            1,
        )

        # CSE Dept Admin approves own department teacher role or Main Admin approves -> same account now holds both
        pending_ta = RoleAssignment.objects.get(
            user=self.cse_admin, role=RoleAssignment.Role.TEACHER, department=self.dept_cse
        )
        self.client.force_login(self.main_admin)
        self.client.post(reverse('accounts:approve_role', args=[pending_ta.pk]))

        self.client.force_login(self.cse_admin)
        self.assertEqual(self.client.get(reverse('dashboard:dept_admin')).status_code, 200)
        self.assertEqual(self.client.get(reverse('dashboard:teacher')).status_code, 200)

        # Dept Admin cannot assign staff roles directly via Main Admin endpoint (403)
        self.assertEqual(
            self.client.post(
                reverse('accounts:assign_staff_role'),
                {
                    'user': self.cse_admin.pk,
                    'role': RoleAssignment.Role.DEPT_ADMIN,
                    'department': self.dept_ece.pk,
                },
            ).status_code,
            403,
        )

        # Student cannot request staff roles or assign roles (403)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse('accounts:request_staff_role')).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('accounts:assign_staff_role'),
                {
                    'user': self.student_user.pk,
                    'role': RoleAssignment.Role.DEPT_ADMIN,
                    'department': self.dept_cse.pk,
                },
            ).status_code,
            403,
        )

    def test_all_four_roles_login_redirection_and_inactive_block(self):
        # Create a linked TeacherProfile + TEACHER role
        teacher_user = User.objects.create_user(
            username='EMP-CSE-05',
            email='teacher05@campusconnect.edu',
            full_name='Prof. Meena',
            password='StrongPass!2026',
            is_active=True,
            is_activated=True,
            account_status=User.AccountStatus.ACTIVE,
        )
        RoleAssignment.objects.create(
            user=teacher_user,
            role=RoleAssignment.Role.TEACHER,
            department=self.dept_cse,
            status=RoleAssignment.Status.APPROVED,
            approved_by=self.cse_admin,
            approved_at=timezone.now(),
        )
        TeacherProfile.objects.create(
            user=teacher_user,
            employee_id='EMP-CSE-05',
            department=self.dept_cse,
            designation='Assistant Professor',
            subject_specialization='Networks',
            created_by=self.cse_admin,
        )

        # Link StudentProfile to existing self.student_user
        div = ClassDivision.objects.create(
            department=self.dept_cse,
            academic_year=2026,
            year_of_study=1,
            semester=1,
            division_name='A',
        )
        StudentProfile.objects.create(
            user=self.student_user,
            register_number='2026CSE010',
            department=self.dept_cse,
            admission_year=2026,
            current_year=1,
            semester=1,
            class_division=div,
            created_by=self.cse_admin,
        )

        # Verify all 4 roles log in through the same login page and redirect to their dashboards
        role_cases = [
            ('mainadmin', 'StrongPass!2026', 'dashboard:main_admin'),
            ('hod_cse', 'StrongPass!2026', 'dashboard:dept_admin'),
            ('EMP-CSE-05', 'StrongPass!2026', 'dashboard:teacher'),
            ('2026CSE010', 'StrongPass!2026', 'dashboard:student'),
        ]
        for identifier, pwd, expected_url_name in role_cases:
            resp = self.client.post(
                reverse('accounts:login'),
                {'identifier': identifier, 'password': pwd},
            )
            self.assertRedirects(resp, reverse(expected_url_name))
            self.client.post(reverse('accounts:logout'))

        # Verify inactive account (is_active=False) cannot log in
        teacher_user.is_active = False
        teacher_user.account_status = User.AccountStatus.SUSPENDED
        teacher_user.save()
        blocked = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'EMP-CSE-05', 'password': 'StrongPass!2026'},
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, 'not active or pending')

    def test_main_admin_edits_and_toggles_dept_admin_accounts(self):
        # Non-main-admin blocked from dept_admin_list, edit, and toggle
        self.client.force_login(self.cse_admin)
        self.assertEqual(self.client.get(reverse('accounts:dept_admin_list')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('accounts:edit_dept_admin', args=[self.ece_admin.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('accounts:toggle_dept_admin', args=[self.ece_admin.pk])).status_code,
            403,
        )

        # Main Admin lists, edits (also assigning Teacher role), and toggles Dept Admin
        self.client.force_login(self.main_admin)
        list_resp = self.client.get(reverse('accounts:dept_admin_list'))
        self.assertContains(list_resp, 'hod_cse')
        self.assertContains(list_resp, 'hod_ece')

        edit_resp = self.client.post(
            reverse('accounts:edit_dept_admin', args=[self.ece_admin.pk]),
            {
                'username': 'hod_ece',
                'email': 'hod.ece@campusconnect.edu',
                'full_name': 'Dr. Ravi S. Kumar',
                'phone': '9876543211',
                'department': self.dept_ece.pk,
                'also_assign_teacher': 'on',
                'is_active': 'on',
            },
        )
        self.assertRedirects(edit_resp, reverse('accounts:dept_admin_list'))
        self.ece_admin.refresh_from_db()
        self.assertEqual(self.ece_admin.full_name, 'Dr. Ravi S. Kumar')
        self.assertTrue(self.ece_admin.has_role(RoleAssignment.Role.TEACHER, self.dept_ece))

        # Deactivate blocks login; reactivate restores login
        self.client.post(reverse('accounts:toggle_dept_admin', args=[self.ece_admin.pk]))
        self.ece_admin.refresh_from_db()
        self.assertFalse(self.ece_admin.can_authenticate_portal())

        self.client.post(reverse('accounts:logout'))
        blocked = self.client.post(
            reverse('accounts:login'),
            {'identifier': 'hod_ece', 'password': 'StrongPass!2026'},
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, 'not active or pending')

        self.client.force_login(self.main_admin)
        self.client.post(reverse('accounts:toggle_dept_admin', args=[self.ece_admin.pk]))
        self.ece_admin.refresh_from_db()
        self.assertTrue(self.ece_admin.can_authenticate_portal())

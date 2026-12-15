from io import StringIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Department
from apps.accounts.models import RoleAssignment, SecurityAuditLog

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

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Department
from apps.accounts.models import RoleAssignment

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

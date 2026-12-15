import getpass
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.audit import log_security_event
from apps.accounts.models import RoleAssignment

User = get_user_model()


class Command(BaseCommand):
    help = 'Securely create the initial Main Administrator account and role assignment.'

    def add_arguments(self, parser):
        parser.add_argument('--username', type=str, help='Username for the Main Administrator')
        parser.add_argument('--email', type=str, help='Email address for the Main Administrator')
        parser.add_argument('--full-name', type=str, help='Full name for the Main Administrator')
        parser.add_argument(
            '--password',
            type=str,
            help='Password (prefer CAMPUSCONNECT_ADMIN_PASSWORD env var or interactive prompt)',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        username = (
            options.get('username')
            or os.environ.get('CAMPUSCONNECT_ADMIN_USERNAME')
            or ''
        ).strip()
        email = (
            options.get('email')
            or os.environ.get('CAMPUSCONNECT_ADMIN_EMAIL')
            or ''
        ).strip().lower()
        full_name = (
            options.get('full_name')
            or os.environ.get('CAMPUSCONNECT_ADMIN_FULL_NAME')
            or ''
        ).strip()
        password = options.get('password') or os.environ.get('CAMPUSCONNECT_ADMIN_PASSWORD')

        if not username:
            username = input('Main Admin username: ').strip()
        if not email:
            email = input('Main Admin email: ').strip().lower()
        if not full_name:
            full_name = input('Main Admin full name: ').strip()

        if not username or not email or not full_name:
            raise CommandError('Username, email, and full name are required.')

        if User.objects.filter(username__iexact=username).exists():
            raise CommandError(f'A user with username "{username}" already exists.')
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError(f'A user with email "{email}" already exists.')

        if not password:
            password = getpass.getpass('Password: ')
            password_confirm = getpass.getpass('Password (again): ')
            if password != password_confirm:
                raise CommandError('Passwords do not match.')

        if not password:
            raise CommandError('Password cannot be empty.')

        temp_user = User(username=username, email=email, full_name=full_name)
        try:
            validate_password(password, user=temp_user)
        except ValidationError as exc:
            raise CommandError('Password validation failed: ' + '; '.join(exc.messages))

        user = User.objects.create_superuser(
            username=username,
            email=email,
            full_name=full_name,
            password=password,
        )

        RoleAssignment.objects.create(
            user=user,
            role=RoleAssignment.Role.MAIN_ADMIN,
            department=None,
            status=RoleAssignment.Status.APPROVED,
            approved_by=user,
            approved_at=timezone.now(),
        )

        log_security_event(
            actor=user,
            action='MAIN_ADMIN_CREATED',
            target_model='User',
            target_id=user.pk,
            details={'username': user.username, 'email': user.email},
        )

        self.stdout.write(
            self.style.SUCCESS(
                f'Main Administrator "{user.username}" ({user.email}) created successfully.'
            )
        )

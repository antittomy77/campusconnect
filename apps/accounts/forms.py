from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from apps.academics.models import Department
from apps.accounts.models import RoleAssignment, TeacherProfile

User = get_user_model()


class CampusLoginForm(forms.Form):
    identifier = forms.CharField(
        label='Username or Email',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Enter username or email',
                'autocomplete': 'username',
                'autofocus': True,
            }
        ),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Enter password',
                'autocomplete': 'current-password',
            }
        ),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        identifier = cleaned_data.get('identifier', '').strip()
        password = cleaned_data.get('password')

        if identifier and password:
            self.user_cache = authenticate(
                self.request,
                username=identifier,
                password=password,
            )
            if self.user_cache is None:
                # Check if user exists but is pending/suspended/unactivated for clearer feedback
                existing = (
                    User.objects.filter(username__iexact=identifier).first()
                    or User.objects.filter(email__iexact=identifier).first()
                )
                if existing and existing.check_password(password) and not existing.can_authenticate_portal():
                    raise ValidationError(
                        'Your account is not active or pending activation/approval.'
                    )
                raise ValidationError('Invalid username/email or password.')

            if not self.user_cache.approved_roles().exists():
                raise ValidationError(
                    'Your account has no approved role assignments. Contact an administrator.'
                )

        return cleaned_data

    def get_user(self):
        return self.user_cache


class CreateDeptAdminForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={'class': 'form-control'}),
    )
    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    also_assign_teacher = forms.BooleanField(
        required=False,
        label='Also assign Teacher role in the same department',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    activation_mode = forms.ChoiceField(
        choices=[
            ('LINK', 'Generate secure one-time activation link (recommended)'),
            ('PASSWORD', 'Set initial password immediately'),
        ],
        initial='LINK',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        help_text='Required only if setting an initial password immediately.',
    )

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError('A user with this username already exists.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('A user with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get('activation_mode')
        password = cleaned.get('password')
        if mode == 'PASSWORD':
            if not password:
                self.add_error('password', 'Initial password is required for immediate activation.')
            else:
                from django.contrib.auth.password_validation import validate_password

                temp_user = User(
                    username=cleaned.get('username', ''),
                    email=cleaned.get('email', ''),
                    full_name=cleaned.get('full_name', ''),
                )
                validate_password(password, user=temp_user)
        return cleaned


class EditDeptAdminForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={'class': 'form-control'}),
    )
    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.all().order_by('code'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    also_assign_teacher = forms.BooleanField(
        required=False,
        label='Also hold Teacher role in this department',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    is_active = forms.BooleanField(
        required=False,
        label='Account Active',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, *args, target_user=None, **kwargs):
        self.target_user = target_user
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = Department.objects.filter(is_active=True).order_by('code')

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        qs = User.objects.filter(username__iexact=username)
        if self.target_user is not None:
            qs = qs.exclude(pk=self.target_user.pk)
        if qs.exists():
            raise ValidationError('A user with this username already exists.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.target_user is not None:
            qs = qs.exclude(pk=self.target_user.pk)
        if qs.exists():
            raise ValidationError('A user with this email already exists.')
        return email


class AssignStaffRoleForm(forms.Form):
    user = forms.ModelChoiceField(
        queryset=User.objects.exclude(
            role_assignments__role=RoleAssignment.Role.STUDENT,
            role_assignments__status__in=[
                RoleAssignment.Status.APPROVED,
                RoleAssignment.Status.PENDING,
            ],
        ).distinct(),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    role = forms.ChoiceField(
        choices=[
            (RoleAssignment.Role.DEPT_ADMIN, 'Department Administrator'),
            (RoleAssignment.Role.TEACHER, 'Teacher'),
        ],
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )


class AccountActivationSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class TeacherAccountRequestForm(forms.Form):
    employee_id = forms.CharField(
        max_length=30,
        label='Employee ID',
        widget=forms.TextInput(
            attrs={'class': 'form-control text-uppercase', 'placeholder': 'e.g., EMP-CSE-05'}
        ),
    )
    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Your full name'}),
    )
    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'faculty@college.edu'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        label='Phone (Optional)',
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True).order_by('name'),
        label='Department',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    designation = forms.CharField(
        max_length=100,
        label='Designation',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., Assistant Professor'}),
    )
    subject_specialization = forms.CharField(
        max_length=200,
        label='Subject Specialization',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., Algorithms, Operating Systems'}),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
    )
    confirm_password = forms.CharField(
        label='Confirm Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
    )

    def clean_employee_id(self):
        emp_id = self.cleaned_data['employee_id'].strip().upper()
        if (
            TeacherProfile.objects.filter(employee_id__iexact=emp_id).exists()
            or User.objects.filter(username__iexact=emp_id).exists()
        ):
            raise ValidationError('A teacher account or request with this Employee ID already exists.')
        return emp_id

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('An account or pending request with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password')
        p2 = cleaned.get('confirm_password')
        if p1 and p2 and p1 != p2:
            self.add_error('confirm_password', 'Passwords do not match.')
        elif p1:
            temp_user = User(
                username=cleaned.get('employee_id', ''),
                email=cleaned.get('email', ''),
                full_name=cleaned.get('full_name', ''),
            )
            validate_password(p1, user=temp_user)
        return cleaned


class DeptAdminAccountRequestForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        label='Username',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., hod_ece'}),
    )
    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(attrs={'class': 'form-control'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        label='Phone (Optional)',
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True).order_by('name'),
        label='Requested Department',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
    )
    confirm_password = forms.CharField(
        label='Confirm Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
    )

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError('An account or pending request with this username already exists.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('An account or pending request with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password')
        p2 = cleaned.get('confirm_password')
        if p1 and p2 and p1 != p2:
            self.add_error('confirm_password', 'Passwords do not match.')
        elif p1:
            temp_user = User(
                username=cleaned.get('username', ''),
                email=cleaned.get('email', ''),
                full_name=cleaned.get('full_name', ''),
            )
            validate_password(p1, user=temp_user)
        return cleaned


class StaffRoleRequestForm(forms.Form):
    role = forms.ChoiceField(
        choices=[
            (RoleAssignment.Role.TEACHER, 'Teacher'),
            (RoleAssignment.Role.DEPT_ADMIN, 'Department Administrator'),
        ],
        label='Requested Role',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True).order_by('name'),
        label='Department',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

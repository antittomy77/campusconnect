from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.academics.models import ClassDivision, Department, Subject, TeachingAssignment
from apps.accounts.models import RoleAssignment, StudentProfile, TeacherProfile

User = get_user_model()


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ['code', 'name', 'description', 'is_active']
        widgets = {
            'code': forms.TextInput(
                attrs={'class': 'form-control text-uppercase', 'placeholder': 'e.g., CSE'}
            ),
            'name': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'e.g., Computer Science and Engineering'}
            ),
            'description': forms.Textarea(
                attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Optional department summary'}
            ),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_code(self):
        code = self.cleaned_data['code'].strip().upper()
        qs = Department.objects.filter(code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('A department with this code already exists.')
        return code

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        qs = Department.objects.filter(name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('A department with this name already exists.')
        return name


class _BaseStudentForm(forms.Form):
    """Shared validation and fields for creating and editing student profiles."""

    register_number = forms.CharField(
        max_length=30,
        label='Register Number',
        widget=forms.TextInput(
            attrs={'class': 'form-control text-uppercase', 'placeholder': 'e.g., 2026CSE001'}
        ),
    )
    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Student full name'}),
    )
    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'student@college.edu'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        label='Phone (Optional)',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contact number'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.none(),
        label='Department',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    admission_year = forms.IntegerField(
        min_value=2000,
        max_value=2100,
        label='Admission Year',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'e.g., 2026'}),
    )
    current_year = forms.TypedChoiceField(
        choices=StudentProfile.YEAR_CHOICES,
        coerce=int,
        label='Current Year',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    semester = forms.TypedChoiceField(
        choices=StudentProfile.SEMESTER_CHOICES,
        coerce=int,
        label='Semester',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    division_name = forms.CharField(
        max_length=10,
        label='Class / Division',
        widget=forms.TextInput(
            attrs={'class': 'form-control text-uppercase', 'placeholder': 'e.g., A'}
        ),
    )

    def __init__(self, *args, allowed_departments=None, student_profile=None, **kwargs):
        self.student_profile = student_profile
        super().__init__(*args, **kwargs)
        dept_qs = allowed_departments if allowed_departments is not None else Department.objects.filter(is_active=True)
        self.fields['department'].queryset = dept_qs
        if not self.is_bound and student_profile is None:
            self.fields['admission_year'].initial = timezone.now().year
            if dept_qs.count() == 1:
                self.fields['department'].initial = dept_qs.first()

    def clean_register_number(self):
        reg = self.cleaned_data['register_number'].strip().upper()
        profile_qs = StudentProfile.objects.filter(register_number__iexact=reg)
        user_qs = User.objects.filter(username__iexact=reg)
        if self.student_profile is not None:
            profile_qs = profile_qs.exclude(pk=self.student_profile.pk)
            user_qs = user_qs.exclude(pk=self.student_profile.user_id)
        if profile_qs.exists() or user_qs.exists():
            raise ValidationError('A student or account with this register number already exists.')
        return reg

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        user_qs = User.objects.filter(email__iexact=email)
        if self.student_profile is not None:
            user_qs = user_qs.exclude(pk=self.student_profile.user_id)
        if user_qs.exists():
            raise ValidationError('An account with this email address already exists.')
        return email

    def clean_division_name(self):
        division = self.cleaned_data['division_name'].strip().upper()
        if not division:
            raise ValidationError('Class/division cannot be empty.')
        return division

    def clean(self):
        cleaned = super().clean()
        year = cleaned.get('current_year')
        sem = cleaned.get('semester')
        if year and sem:
            valid_semesters = {2 * year - 1, 2 * year}
            if sem not in valid_semesters:
                self.add_error(
                    'semester',
                    f'Semester {sem} does not match Year {year} '
                    f'(valid semesters: {2 * year - 1} or {2 * year}).',
                )
        return cleaned


class StudentCreateForm(_BaseStudentForm):
    activation_mode = forms.ChoiceField(
        choices=[
            ('LINK', 'Generate secure one-time activation link'),
            ('PASSWORD', 'Set initial password immediately'),
        ],
        initial='PASSWORD',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    password = forms.CharField(
        required=False,
        label='Initial Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Minimum 8 characters'}),
        help_text='Required when activating immediately with an initial password.',
    )

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get('activation_mode')
        password = cleaned.get('password')
        if mode == 'PASSWORD':
            if not password:
                self.add_error('password', 'Initial password is required for immediate activation.')
            else:
                temp_user = User(
                    username=cleaned.get('register_number', ''),
                    email=cleaned.get('email', ''),
                    full_name=cleaned.get('full_name', ''),
                )
                validate_password(password, user=temp_user)
        return cleaned


class StudentEditForm(_BaseStudentForm):
    status = forms.ChoiceField(
        choices=StudentProfile.Status.choices,
        label='Enrollment Status',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )


class _BaseTeacherForm(forms.Form):
    """Shared validation and fields for creating and editing teacher profiles."""

    employee_id = forms.CharField(
        max_length=30,
        label='Employee ID',
        widget=forms.TextInput(
            attrs={'class': 'form-control text-uppercase', 'placeholder': 'e.g., EMP-CSE-01'}
        ),
    )
    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Teacher full name'}),
    )
    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'teacher@college.edu'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        label='Phone (Optional)',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contact number'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.none(),
        label='Department',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    designation = forms.CharField(
        max_length=100,
        label='Designation',
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': 'e.g., Assistant Professor'}
        ),
    )
    subject_specialization = forms.CharField(
        max_length=200,
        label='Subject Specialization',
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': 'e.g., Data Structures, DBMS'}
        ),
    )

    def __init__(self, *args, allowed_departments=None, teacher_profile=None, **kwargs):
        self.teacher_profile = teacher_profile
        super().__init__(*args, **kwargs)
        dept_qs = allowed_departments if allowed_departments is not None else Department.objects.filter(is_active=True)
        self.fields['department'].queryset = dept_qs
        if not self.is_bound and teacher_profile is None and dept_qs.count() == 1:
            self.fields['department'].initial = dept_qs.first()

    def clean_employee_id(self):
        emp_id = self.cleaned_data['employee_id'].strip().upper()
        profile_qs = TeacherProfile.objects.filter(employee_id__iexact=emp_id)
        user_qs = User.objects.filter(username__iexact=emp_id)
        if self.teacher_profile is not None:
            profile_qs = profile_qs.exclude(pk=self.teacher_profile.pk)
            user_qs = user_qs.exclude(pk=self.teacher_profile.user_id)
        if profile_qs.exists() or user_qs.exists():
            raise ValidationError('A teacher or account with this Employee ID already exists.')
        return emp_id

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        user_qs = User.objects.filter(email__iexact=email)
        if self.teacher_profile is not None:
            user_qs = user_qs.exclude(pk=self.teacher_profile.user_id)
        if user_qs.exists():
            raise ValidationError('An account with this email address already exists.')
        return email


class TeacherCreateForm(_BaseTeacherForm):
    activation_mode = forms.ChoiceField(
        choices=[
            ('LINK', 'Generate secure one-time activation link'),
            ('PASSWORD', 'Set initial password immediately'),
        ],
        initial='PASSWORD',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    password = forms.CharField(
        required=False,
        label='Initial Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Minimum 8 characters'}),
        help_text='Required when activating immediately with an initial password.',
    )

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get('activation_mode')
        password = cleaned.get('password')
        if mode == 'PASSWORD':
            if not password:
                self.add_error('password', 'Initial password is required for immediate activation.')
            else:
                temp_user = User(
                    username=cleaned.get('employee_id', ''),
                    email=cleaned.get('email', ''),
                    full_name=cleaned.get('full_name', ''),
                )
                validate_password(password, user=temp_user)
        return cleaned


class TeacherEditForm(_BaseTeacherForm):
    status = forms.ChoiceField(
        choices=TeacherProfile.Status.choices,
        label='Account Status',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['department', 'code', 'name', 'semester', 'is_active']
        widgets = {
            'department': forms.Select(attrs={'class': 'form-select'}),
            'code': forms.TextInput(attrs={'class': 'form-control text-uppercase', 'placeholder': 'e.g., CS301'}),
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., Data Structures'}),
            'semester': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, allowed_departments=None, **kwargs):
        super().__init__(*args, **kwargs)
        dept_qs = allowed_departments if allowed_departments is not None else Department.objects.filter(is_active=True)
        self.fields['department'].queryset = dept_qs
        if not self.is_bound and not self.instance.pk and dept_qs.count() == 1:
            self.fields['department'].initial = dept_qs.first()

    def clean_code(self):
        code = self.cleaned_data['code'].strip().upper()
        qs = Subject.objects.filter(code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('A subject with this code already exists.')
        return code


class TeachingAssignmentForm(forms.Form):
    teacher = forms.ModelChoiceField(
        queryset=User.objects.none(),
        label='Teacher',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.none(),
        label='Subject',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    class_division = forms.ModelChoiceField(
        queryset=ClassDivision.objects.none(),
        label='Class / Division',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    academic_year = forms.IntegerField(
        min_value=2000,
        max_value=2100,
        label='Academic Year',
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )

    def __init__(self, *args, allowed_departments=None, **kwargs):
        super().__init__(*args, **kwargs)
        dept_qs = allowed_departments if allowed_departments is not None else Department.objects.filter(is_active=True)
        dept_ids = list(dept_qs.values_list('pk', flat=True))

        self.fields['teacher'].queryset = (
            User.objects.filter(
                is_active=True,
                role_assignments__role=RoleAssignment.Role.TEACHER,
                role_assignments__status=RoleAssignment.Status.APPROVED,
                role_assignments__department_id__in=dept_ids,
            )
            .distinct()
            .order_by('full_name')
        )
        self.fields['subject'].queryset = Subject.objects.filter(
            department_id__in=dept_ids, is_active=True
        ).select_related('department')
        self.fields['class_division'].queryset = ClassDivision.objects.filter(
            department_id__in=dept_ids, is_active=True
        ).select_related('department')
        if not self.is_bound:
            self.fields['academic_year'].initial = timezone.now().year

    def clean(self):
        cleaned = super().clean()
        teacher = cleaned.get('teacher')
        subject = cleaned.get('subject')
        class_division = cleaned.get('class_division')
        academic_year = cleaned.get('academic_year')

        if subject and class_division and subject.department_id != class_division.department_id:
            raise ValidationError('Subject and Class/Division must belong to the same department.')

        if teacher and subject and class_division and academic_year:
            if TeachingAssignment.objects.filter(
                teacher=teacher,
                subject=subject,
                class_division=class_division,
                academic_year=academic_year,
            ).exists():
                raise ValidationError(
                    'This teacher is already assigned to that subject and class for this academic year.'
                )
        return cleaned

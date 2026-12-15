from django import forms
from django.core.exceptions import ValidationError

from apps.academics.models import Department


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

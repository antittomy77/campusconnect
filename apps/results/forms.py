from django import forms
from django.utils import timezone

from apps.academics.models import ClassDivision, Subject
from apps.results.models import SemesterResult


class ResultSelectionForm(forms.Form):
    academic_year = forms.TypedChoiceField(
        coerce=int,
        label='Academic Year',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    semester = forms.TypedChoiceField(
        choices=SemesterResult.SEMESTER_CHOICES,
        coerce=int,
        label='Semester',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    class_division = forms.ModelChoiceField(
        queryset=ClassDivision.objects.none(),
        label='Class / Division',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.none(),
        label='Subject',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, assignments_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        assignments = list(assignments_qs) if assignments_qs is not None else []
        years = sorted({ta.academic_year for ta in assignments}, reverse=True)
        if not years:
            years = [timezone.now().year]
        self.fields['academic_year'].choices = [(y, str(y)) for y in years]

        class_ids = list({ta.class_division_id for ta in assignments})
        subject_ids = list({ta.subject_id for ta in assignments})

        self.fields['class_division'].queryset = ClassDivision.objects.filter(
            pk__in=class_ids
        ).select_related('department')
        self.fields['subject'].queryset = Subject.objects.filter(
            pk__in=subject_ids
        ).select_related('department')

        if not self.is_bound and len(assignments) == 1:
            ta = assignments[0]
            self.fields['academic_year'].initial = ta.academic_year
            self.fields['semester'].initial = ta.subject.semester
            self.fields['class_division'].initial = ta.class_division
            self.fields['subject'].initial = ta.subject

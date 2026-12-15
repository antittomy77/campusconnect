from django import forms
from django.utils import timezone

from apps.academics.models import TeachingAssignment
from apps.attendance.models import AttendanceSession


class AttendanceSessionFilterForm(forms.Form):
    assignment = forms.ModelChoiceField(
        queryset=TeachingAssignment.objects.none(),
        label='Assigned Class & Subject',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    date = forms.DateField(
        label='Attendance Date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    session_number = forms.IntegerField(
        min_value=1,
        max_value=12,
        initial=1,
        label='Session #',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 12}),
    )

    def __init__(self, *args, assignments_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = assignments_qs if assignments_qs is not None else TeachingAssignment.objects.none()
        self.fields['assignment'].queryset = qs
        if not self.is_bound:
            self.fields['date'].initial = timezone.localdate()
            if qs.count() == 1:
                self.fields['assignment'].initial = qs.first()


class AttendanceSessionMetaForm(forms.Form):
    status = forms.ChoiceField(
        choices=AttendanceSession.Status.choices,
        initial=AttendanceSession.Status.CONDUCTED,
        label='Session Status',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'}),
    )
    remarks = forms.CharField(
        required=False,
        max_length=255,
        label='Remarks (Optional)',
        widget=forms.TextInput(
            attrs={'class': 'form-control form-control-sm', 'placeholder': 'Topic covered or cancellation note'}
        ),
    )

from django import forms

from appointments.models import Appointment


class AppointmentReportFilterForm(forms.Form):
    from_date = forms.DateField(
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(attrs={"type": "date"}),
        label="From date",
    )
    to_date = forms.DateField(
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(attrs={"type": "date"}),
        label="To date",
    )
    status = forms.ChoiceField(
        required=False,
        choices=[("", "All statuses"), *Appointment.Status.choices],
    )

    def clean(self):
        cleaned_data = super().clean()
        from_date = cleaned_data.get("from_date")
        to_date = cleaned_data.get("to_date")
        if from_date and to_date and from_date > to_date:
            self.add_error("to_date", "End date must be on or after start date.")
        return cleaned_data

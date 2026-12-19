from django import forms
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from doctors.models import Doctor

from .models import Appointment
from .slots import available_slots_for


class AppointmentFilterForm(forms.Form):
    query = forms.CharField(
        required=False,
        max_length=100,
        label="Search",
        widget=forms.TextInput(
            attrs={"placeholder": "Reference, doctor or service"}
        ),
    )
    status = forms.ChoiceField(
        required=False,
        choices=[("", "All statuses"), *Appointment.Status.choices],
    )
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

    def clean(self):
        cleaned_data = super().clean()
        from_date = cleaned_data.get("from_date")
        to_date = cleaned_data.get("to_date")
        if from_date and to_date and from_date > to_date:
            self.add_error("to_date", "End date must be on or after start date.")
        return cleaned_data


class AppointmentBookingForm(forms.Form):
    doctor = forms.ModelChoiceField(
        queryset=Doctor.objects.none(),
        empty_label="Choose a doctor",
        widget=forms.Select(attrs={"autocomplete": "off"}),
    )
    appointment_date = forms.DateField(
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(
            attrs={
                "type": "date",
            }
        ),
    )
    start_time = forms.ChoiceField(
        choices=[("", "Choose a date and doctor first")],
        widget=forms.Select(attrs={"data-appointment-slots": "true"}),
    )
    reason = forms.CharField(
        max_length=500,
        strip=True,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "maxlength": "500",
                "placeholder": "Brief reason for the visit (avoid sensitive details)",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doctor"].queryset = Doctor.objects.filter(
            is_active=True
        ).order_by("display_order", "name")
        self.doctor_fees = {
            str(doctor_id): str(fee)
            for doctor_id, fee in self.fields["doctor"].queryset.values_list(
                "pk",
                "consultation_fee",
            )
            if fee is not None
        }
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["appointment_date"].widget.attrs["min"] = (
            timezone.localdate().isoformat()
        )

        doctor_value = (
            self.data.get(self.add_prefix("doctor"))
            if self.is_bound
            else self.initial.get("doctor")
        )
        date_value = (
            self.data.get(self.add_prefix("appointment_date"))
            if self.is_bound
            else self.initial.get("appointment_date")
        )
        if hasattr(doctor_value, "pk"):
            doctor_value = doctor_value.pk
        try:
            doctor = self.fields["doctor"].queryset.filter(
                pk=int(doctor_value)
            ).first()
        except (TypeError, ValueError):
            doctor = None
        self.selected_doctor = doctor

        if hasattr(date_value, "isoformat"):
            appointment_date = date_value
        else:
            appointment_date = parse_date(str(date_value or ""))

        if doctor and appointment_date:
            slots = available_slots_for(doctor, appointment_date)
            self.fields["start_time"].choices = [
                ("", "Choose an available time"),
                *[
                    (slot.strftime("%H:%M"), slot.strftime("%I:%M %p").lstrip("0"))
                    for slot in slots
                ],
            ]

    def clean_reason(self):
        reason = self.cleaned_data["reason"].strip()
        if len(reason) < 3:
            raise forms.ValidationError(
                "Enter a brief reason of at least 3 characters."
            )
        return reason

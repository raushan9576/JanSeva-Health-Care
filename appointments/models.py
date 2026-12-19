import secrets
from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from accounts.models import PatientProfile
from doctors.models import (
    Doctor,
    DoctorAvailabilityException,
    DoctorSchedule,
    clinic_operating_hours,
)
from services.models import Service


def generate_booking_reference():
    return f"JSHC-{secrets.token_hex(16).upper()}"


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending confirmation"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No show"

    patient = models.ForeignKey(
        PatientProfile,
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    schedule = models.ForeignKey(
        DoctorSchedule,
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments",
    )
    reference = models.CharField(
        max_length=37,
        unique=True,
        default=generate_booking_reference,
        editable=False,
    )
    appointment_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    reason = models.CharField(max_length=500, blank=True)
    consultation_fee_at_booking = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Doctor's fee when this appointment request was created.",
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    reserved_slot = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
        editable=False,
        help_text="Database-enforced key for an active appointment slot.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["appointment_date", "start_time"]
        indexes = [
            models.Index(
                fields=["doctor", "appointment_date", "status"],
                name="appt_doctor_date_status_idx",
            ),
            models.Index(
                fields=["patient", "appointment_date"],
                name="appt_patient_date_idx",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        reserving_statuses = {self.Status.PENDING, self.Status.CONFIRMED}
        if self.doctor_id and self.status in reserving_statuses:
            if not self.doctor.is_active:
                errors["doctor"] = "Appointments require an active doctor."
        if self.schedule_id and self.doctor_id:
            if self.schedule.doctor_id != self.doctor_id:
                errors["schedule"] = "Choose a schedule belonging to this doctor."
            elif (
                self.status in reserving_statuses
                and self.appointment_date
                and self.start_time
            ):
                if self.appointment_date.weekday() != self.schedule.weekday:
                    errors["appointment_date"] = (
                        "The selected doctor does not have this schedule on that day."
                    )
                elif not self.schedule.is_active:
                    errors["schedule"] = "The selected schedule is inactive."
                elif not (
                    self.schedule.start_time
                    <= self.start_time
                    < self.schedule.end_time
                ):
                    errors["start_time"] = (
                        "Appointment time must be within the doctor's schedule."
                    )
                elif self.start_time.second or self.start_time.microsecond:
                    errors["start_time"] = (
                        "Appointment times must use whole minutes."
                    )
                else:
                    opening_time, closing_time = clinic_operating_hours()
                    minutes_from_open = (
                        self.start_time.hour * 60
                        + self.start_time.minute
                        - (
                            self.schedule.start_time.hour * 60
                            + self.schedule.start_time.minute
                        )
                    )
                    duration_minutes = (
                        self.schedule.effective_slot_duration_minutes
                    )
                    appointment_end_minutes = (
                        self.start_time.hour * 60
                        + self.start_time.minute
                        + duration_minutes
                    )
                    schedule_end_minutes = (
                        self.schedule.end_time.hour * 60
                        + self.schedule.end_time.minute
                    )
                    if (
                        opening_time is None
                        or closing_time is None
                        or self.start_time < opening_time
                        or appointment_end_minutes
                        > closing_time.hour * 60 + closing_time.minute
                    ):
                        errors["start_time"] = (
                            "Appointment times must be within clinic operating hours."
                        )
                    elif appointment_end_minutes > schedule_end_minutes:
                        errors["start_time"] = (
                            "The appointment slot must finish before the schedule ends."
                        )
                    elif minutes_from_open % duration_minutes:
                        errors["start_time"] = (
                            "Appointment time must align with the schedule's slot duration."
                        )
                    elif self.schedule.breaks.filter(
                        start_time__lt=(
                            datetime.combine(
                                self.appointment_date,
                                self.start_time,
                            )
                            + timedelta(minutes=duration_minutes)
                        ).time(),
                        end_time__gt=self.start_time,
                    ).exists():
                        errors["start_time"] = (
                            "The selected appointment overlaps a doctor's break."
                        )
                    elif DoctorAvailabilityException.objects.filter(
                        doctor_id=self.doctor_id,
                        date=self.appointment_date,
                        is_active=True,
                    ).filter(
                        Q(start_time__isnull=True, end_time__isnull=True)
                        | Q(
                            start_time__lt=(
                                datetime.combine(
                                    self.appointment_date,
                                    self.start_time,
                                )
                                + timedelta(minutes=duration_minutes)
                            ).time(),
                            end_time__gt=self.start_time,
                        )
                    ).exists():
                        errors["start_time"] = (
                            "The doctor is not available during this appointment."
                        )
                    else:
                        appointment_end = (
                            datetime.combine(
                                self.appointment_date,
                                self.start_time,
                            )
                            + timedelta(minutes=duration_minutes)
                        ).time()
                        other_appointments = Appointment.objects.select_related(
                            "schedule"
                        ).filter(
                            doctor_id=self.doctor_id,
                            appointment_date=self.appointment_date,
                            reserved_slot__isnull=False,
                        ).exclude(pk=self.pk)
                        for other in other_appointments:
                            other_duration = (
                                other.schedule.effective_slot_duration_minutes
                            )
                            other_end = (
                                datetime.combine(
                                    self.appointment_date,
                                    other.start_time,
                                )
                                + timedelta(minutes=other_duration)
                            ).time()
                            if (
                                other.start_time < appointment_end
                                and other_end > self.start_time
                            ):
                                errors["start_time"] = (
                                    "This appointment overlaps another booking."
                                )
                                break
        if (
            self.appointment_date
            and self.appointment_date < timezone.localdate()
            and self.status in reserving_statuses
        ):
            errors["appointment_date"] = (
                "A pending or confirmed appointment cannot be in the past."
            )
        if (
            self.appointment_date == timezone.localdate()
            and self.start_time
            and self.status in reserving_statuses
        ):
            local_now = timezone.localtime()
            if self.start_time <= local_now.time().replace(
                second=0,
                microsecond=0,
            ):
                errors["start_time"] = "A pending appointment time must be in the future."
        if self.patient_id and self.patient.user.role != self.patient.user.Role.PATIENT:
            errors["patient"] = "Appointments must belong to a patient account."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.status in {self.Status.CANCELLED, self.Status.REJECTED}:
            self.reserved_slot = None
        elif self.doctor_id and self.appointment_date and self.start_time:
            self.reserved_slot = (
                f"{self.doctor_id}:{self.appointment_date:%Y%m%d}:"
                f"{self.start_time:%H%M%S}"
            )
        self.full_clean()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "reserved_slot",
                "updated_at",
            }
        return super().save(*args, **kwargs)

    def transition_to(self, new_status):
        transitions = {
            self.Status.PENDING: {
                self.Status.CONFIRMED,
                self.Status.REJECTED,
                self.Status.CANCELLED,
            },
            self.Status.CONFIRMED: {
                self.Status.COMPLETED,
                self.Status.CANCELLED,
                self.Status.NO_SHOW,
            },
        }
        if new_status == self.status:
            return
        if new_status not in transitions.get(self.status, set()):
            raise ValidationError(
                {"status": f"Cannot change {self.get_status_display()} to that status."}
            )
        if new_status in {self.Status.COMPLETED, self.Status.NO_SHOW}:
            appointment_datetime = timezone.make_aware(
                datetime.combine(self.appointment_date, self.start_time),
                timezone.get_current_timezone(),
            )
            if appointment_datetime > timezone.now():
                raise ValidationError(
                    {"status": "An appointment cannot be completed before its time."}
                )
        self.status = new_status
        self.save(update_fields=["status"])

    @property
    def can_patient_cancel(self):
        if self.status not in {self.Status.PENDING, self.Status.CONFIRMED}:
            return False
        appointment_datetime = timezone.make_aware(
            datetime.combine(self.appointment_date, self.start_time),
            timezone.get_current_timezone(),
        )
        return appointment_datetime > timezone.now()

    def __str__(self):
        return (
            f"{self.reference} · {self.appointment_date} {self.start_time:%H:%M} — "
            f"{self.doctor} ({self.get_status_display()})"
        )

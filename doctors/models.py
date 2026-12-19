from datetime import time

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import (
    FileExtensionValidator,
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.db.models import F, Q
from django.utils.text import slugify


def clinic_operating_hours():
    from dashboard.models import ClinicSettings

    settings_record = ClinicSettings.objects.filter(pk=1).first()
    if settings_record is None:
        return time(7, 0), time(19, 0)
    return settings_record.opening_time, settings_record.closing_time


class Doctor(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="doctor_profile",
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    qualifications = models.CharField(max_length=255, blank=True)
    designation = models.CharField(max_length=150, blank=True)
    specialization = models.CharField(max_length=120, blank=True)
    procedures = models.TextField(blank=True)
    previous_hospital_experience = models.TextField(blank=True)
    experience_years = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MaxValueValidator(80)],
    )
    display_order = models.PositiveSmallIntegerField(
        default=0,
        blank=True,
        db_index=True,
    )
    bio = models.TextField(blank=True)
    phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^[0-9+().\-\s]{7,20}$",
                message="Enter a valid phone number.",
            )
        ],
    )
    consultation_fee = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Current consultation fee for this doctor.",
    )
    image = models.ImageField(
        upload_to="doctors/",
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"])
        ],
    )
    services = models.ManyToManyField(
        "services.Service",
        related_name="doctors",
        blank=True,
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]
        indexes = [
            models.Index(fields=["is_active", "name"], name="doctor_active_name_idx"),
        ]

    def clean(self):
        super().clean()
        if self.experience_years is not None and self.experience_years > 80:
            raise ValidationError(
                {"experience_years": "Experience must be 80 years or less."}
            )
        if self.user_id and self.user.role != self.user.Role.DOCTOR:
            raise ValidationError(
                {"user": "The linked account must have the doctor role."}
            )
        if not self.slug and self.name:
            self.slug = slugify(self.name)

    def __str__(self):
        return self.name


class DoctorSchedule(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_duration_minutes = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(5), MaxValueValidator(240)],
        help_text=(
            "Optional. Blank schedules use the configurable default appointment "
            "duration from Django settings."
        ),
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["doctor__name", "weekday", "start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "weekday", "start_time"],
                name="unique_doctor_weekday_start",
            ),
            models.CheckConstraint(
                condition=Q(end_time__gt=F("start_time")),
                name="doctor_schedule_end_after_start",
            ),
            models.CheckConstraint(
                condition=Q(slot_duration_minutes__isnull=True)
                | (
                    Q(slot_duration_minutes__gte=5)
                    & Q(slot_duration_minutes__lte=240)
                ),
                name="doctor_schedule_slot_duration_range",
            ),
            models.CheckConstraint(
                condition=Q(weekday__gte=0) & Q(weekday__lte=6),
                name="doctor_schedule_weekday_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["doctor", "weekday", "is_active"],
                name="schedule_doctor_day_idx",
            ),
        ]

    @property
    def effective_slot_duration_minutes(self):
        if self.slot_duration_minutes is not None:
            return self.slot_duration_minutes
        return settings.APPOINTMENT_DEFAULT_SLOT_DURATION_MINUTES

    def clean(self):
        super().clean()
        errors = {}
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            errors["end_time"] = "Schedule end time must be after its start time."
        if self.start_time and (self.start_time.second or self.start_time.microsecond):
            errors["start_time"] = "Schedule times must use whole minutes."
        if self.end_time and (self.end_time.second or self.end_time.microsecond):
            errors["end_time"] = "Schedule times must use whole minutes."
        if self.weekday is not None and not 0 <= self.weekday <= 6:
            errors["weekday"] = "Choose a weekday from Monday through Sunday."
        if self.slot_duration_minutes is not None and not (
            5 <= self.slot_duration_minutes <= 240
        ):
            errors["slot_duration_minutes"] = (
                "Slot duration must be between 5 and 240 minutes."
            )
        opening_time, closing_time = clinic_operating_hours()
        if opening_time is None or closing_time is None:
            errors["start_time"] = (
                "Configure clinic opening and closing times before adding schedules."
            )
        elif self.start_time and self.end_time and (
            self.start_time < opening_time or self.end_time > closing_time
        ):
            errors["start_time"] = (
                "Doctor schedules must fall within clinic operating hours."
            )
        if (
            self.doctor_id
            and self.weekday is not None
            and self.start_time
            and self.end_time
        ):
            overlapping = DoctorSchedule.objects.filter(
                doctor_id=self.doctor_id,
                weekday=self.weekday,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            ).exclude(pk=self.pk)
            if overlapping.exists():
                errors["start_time"] = (
                    "This schedule overlaps another schedule for the doctor."
                )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.doctor} · {self.get_weekday_display()} "
            f"{self.start_time:%H:%M}–{self.end_time:%H:%M}"
        )


class DoctorScheduleBreak(models.Model):
    schedule = models.ForeignKey(
        DoctorSchedule,
        on_delete=models.CASCADE,
        related_name="breaks",
    )
    start_time = models.TimeField()
    end_time = models.TimeField()
    label = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["start_time"]

    def clean(self):
        super().clean()
        errors = {}
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            errors["end_time"] = "Break end time must be after its start time."
        if self.schedule_id and self.start_time and self.end_time:
            if (
                self.start_time.second
                or self.start_time.microsecond
                or self.end_time.second
                or self.end_time.microsecond
            ):
                errors["start_time"] = "Break times must use whole minutes."
            if (
                self.start_time < self.schedule.start_time
                or self.end_time > self.schedule.end_time
            ):
                errors["start_time"] = (
                    "A break must be within the doctor's configured schedule."
                )
            overlapping = DoctorScheduleBreak.objects.filter(
                schedule_id=self.schedule_id,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            ).exclude(pk=self.pk)
            if overlapping.exists():
                errors["start_time"] = "This break overlaps another break."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        label = f"{self.label}: " if self.label else ""
        return f"{self.schedule} · {label}{self.start_time:%H:%M}–{self.end_time:%H:%M}"


class DoctorAvailabilityException(models.Model):
    class Kind(models.TextChoices):
        HOLIDAY = "holiday", "Holiday"
        LEAVE = "leave", "Leave"

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="availability_exceptions",
    )
    date = models.DateField(db_index=True)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    start_time = models.TimeField(
        null=True,
        blank=True,
        help_text="Leave both times blank for a full-day holiday or leave.",
    )
    end_time = models.TimeField(null=True, blank=True)
    reason = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["date", "doctor__name", "start_time"]
        indexes = [
            models.Index(
                fields=["doctor", "date", "is_active"],
                name="doctor_exception_date_idx",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if (self.start_time is None) != (self.end_time is None):
            errors["end_time"] = (
                "Set both times for partial-day leave, or leave both blank "
                "for the full day."
            )
        elif self.start_time and self.end_time:
            if (
                self.start_time.second
                or self.start_time.microsecond
                or self.end_time.second
                or self.end_time.microsecond
            ):
                errors["start_time"] = "Leave times must use whole minutes."
            if self.end_time <= self.start_time:
                errors["end_time"] = "End time must be after start time."
            opening_time, closing_time = clinic_operating_hours()
            if (
                opening_time
                and closing_time
                and (
                    self.start_time < opening_time
                    or self.end_time > closing_time
                )
            ):
                errors["start_time"] = (
                    "Doctor leave must fall within clinic operating hours."
                )
        if self.is_active and self.doctor_id and self.date:
            existing = DoctorAvailabilityException.objects.filter(
                doctor_id=self.doctor_id,
                date=self.date,
                is_active=True,
            ).exclude(pk=self.pk)
            if self.start_time is None and self.end_time is None:
                overlap = existing.exists()
            elif self.start_time and self.end_time:
                overlap = existing.filter(
                    Q(start_time__isnull=True, end_time__isnull=True)
                    | Q(
                        start_time__lt=self.end_time,
                        end_time__gt=self.start_time,
                    )
                ).exists()
            else:
                overlap = False
            if overlap:
                errors["date"] = (
                    "This holiday or leave overlaps another active exception."
                )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        if self.start_time and self.end_time:
            period = f"{self.start_time:%H:%M}–{self.end_time:%H:%M}"
        else:
            period = "all day"
        return f"{self.doctor} · {self.date} · {self.get_kind_display()} ({period})"

from datetime import time

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q


class ClinicSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    clinic_name = models.CharField(max_length=150, default="Jan Seva Health Care")
    clinic_name_hindi = models.CharField(
        max_length=150,
        default="जन सेवा हेल्थ केयर",
        blank=True,
    )
    address = models.CharField(max_length=300, blank=True)
    email = models.EmailField(blank=True)
    primary_phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^[0-9+().\-\s]{7,20}$",
                message="Enter a valid phone number.",
            )
        ],
    )
    secondary_phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^[0-9+().\-\s]{7,20}$",
                message="Enter a valid phone number.",
            )
        ],
    )
    tertiary_phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^[0-9+().\-\s]{7,20}$",
                message="Enter a valid phone number.",
            )
        ],
    )
    opening_time = models.TimeField(default=time(7, 0))
    closing_time = models.TimeField(default=time(19, 0))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "clinic settings"
        verbose_name_plural = "clinic settings"
        constraints = [
            models.CheckConstraint(
                condition=Q(id=1),
                name="clinic_settings_singleton_id",
            ),
            models.CheckConstraint(
                condition=(
                    Q(opening_time__isnull=True)
                    | Q(closing_time__isnull=True)
                    | Q(closing_time__gt=models.F("opening_time"))
                ),
                name="clinic_hours_end_after_start",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.opening_time
            and self.closing_time
            and self.closing_time <= self.opening_time
        ):
            raise ValidationError(
                {"closing_time": "Closing time must be after opening time."}
            )
        if self.pk not in (None, 1):
            raise ValidationError("Only one clinic settings record is allowed.")

    def save(self, *args, **kwargs):
        if self.pk not in (None, 1):
            raise ValidationError("Only one clinic settings record is allowed.")
        self.pk = 1
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.clinic_name


class Notification(models.Model):
    class Category(models.TextChoices):
        APPOINTMENT = "appointment", "Appointment"
        ACCOUNT = "account", "Account"
        ENQUIRY = "enquiry", "Enquiry"
        SYSTEM = "system", "System"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(
        max_length=16,
        choices=Category.choices,
        default=Category.SYSTEM,
    )
    title = models.CharField(max_length=150)
    message = models.CharField(max_length=500)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "is_read", "created_at"],
                name="notification_user_read_idx",
            ),
        ]

    def __str__(self):
        return f"{self.title} · {self.user}"


class WebsiteContent(models.Model):
    class Section(models.TextChoices):
        HOME_HERO = "home_hero", "Homepage hero"
        ABOUT_CLINIC = "about_clinic", "About the clinic"
        WHY_CHOOSE_US = "why_choose_us", "Why choose us"
        APPOINTMENT_CTA = "appointment_cta", "Appointment call to action"

    section = models.CharField(
        max_length=24,
        choices=Section.choices,
        unique=True,
    )
    heading = models.CharField(max_length=180)
    body = models.TextField()
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section"]
        permissions = [
            ("view_clinic_dashboard", "Can view clinic analytics dashboard"),
        ]

    def clean(self):
        super().clean()
        self.heading = self.heading.strip()
        self.body = self.body.strip()
        errors = {}
        if not self.heading:
            errors["heading"] = "A section heading is required."
        if not self.body:
            errors["body"] = "Section content is required."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.get_section_display()

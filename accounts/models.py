from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator
from django.db import models
from django.utils import timezone


class ClinicUserManager(UserManager):
    def create_user(self, username, email=None, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = email.strip().lower()
        extra_fields.setdefault("role", ClinicUser.Role.PATIENT)
        return super().create_user(username, email, password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = email.strip().lower()
        if extra_fields.get("role", ClinicUser.Role.ADMIN) != ClinicUser.Role.ADMIN:
            raise ValueError("A superuser must have the administrator role.")
        extra_fields.setdefault("role", ClinicUser.Role.ADMIN)
        return super().create_superuser(
            username, email, password, **extra_fields
        )


class ClinicUser(AbstractUser):
    class Role(models.TextChoices):
        PATIENT = "patient", "Patient"
        DOCTOR = "doctor", "Doctor"
        STAFF = "staff", "Clinic staff"
        ADMIN = "admin", "Administrator"

    role = models.CharField(
        max_length=12,
        choices=Role.choices,
        default=Role.PATIENT,
        db_index=True,
    )
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(default=timezone.now, editable=False)

    objects = ClinicUserManager()

    def clean(self):
        super().clean()
        self.email = self.email.strip().lower()
        if self.is_superuser and self.role != self.Role.ADMIN:
            raise ValidationError(
                {"role": "Superusers must have the administrator role."}
            )

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        self.updated_at = timezone.now()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"updated_at"}
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.get_full_name() or self.username


class PatientProfile(models.Model):
    class Gender(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        OTHER = "other", "Other"
        UNSPECIFIED = "unspecified", "Prefer not to say"

    user = models.OneToOneField(
        ClinicUser,
        on_delete=models.CASCADE,
        related_name="patient_profile",
    )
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
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(
        max_length=12,
        choices=Gender.choices,
        default=Gender.UNSPECIFIED,
    )
    address = models.CharField(max_length=300, blank=True)
    photo = models.ImageField(
        upload_to="patients/profiles/",
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"])
        ],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["phone"], name="patient_phone_idx")]

    def clean(self):
        super().clean()
        if self.date_of_birth and self.date_of_birth > timezone.localdate():
            raise ValidationError(
                {"date_of_birth": "Date of birth cannot be in the future."}
            )
        if self.user_id and self.user.role != ClinicUser.Role.PATIENT:
            raise ValidationError(
                {"user": "A patient profile must belong to a patient account."}
            )

    def __str__(self):
        return f"Patient profile: {self.user}"

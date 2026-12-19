from django.core.validators import RegexValidator
from django.db import models


class EnquiryBase(models.Model):
    name = models.CharField(max_length=120)
    phone = models.CharField(
        max_length=20,
        validators=[
            RegexValidator(
                regex=r"^[0-9+().\-\s]{7,20}$",
                message="Enter a valid phone number.",
            )
        ],
    )
    details = models.CharField(max_length=500)
    privacy_accepted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]

    def clean(self):
        super().clean()
        self.name = self.name.strip()
        self.phone = self.phone.strip()
        self.details = self.details.strip()
        errors = {}
        if not self.name:
            errors["name"] = "Name is required."
        if not self.phone:
            errors["phone"] = "Phone number is required."
        if not self.details:
            errors["details"] = "Enquiry details are required."
        if not self.privacy_accepted:
            errors["privacy_accepted"] = "Consent is required to store this enquiry."
        if errors:
            from django.core.exceptions import ValidationError

            raise ValidationError(errors)


class LabEnquiry(EnquiryBase):
    class Status(models.TextChoices):
        NEW = "new", "New"
        IN_PROGRESS = "in_progress", "In progress"
        RESPONDED = "responded", "Responded"
        CLOSED = "closed", "Closed"

    selected_item = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True,
    )

    class Meta(EnquiryBase.Meta):
        verbose_name = "lab enquiry"
        verbose_name_plural = "lab enquiries"

    def __str__(self):
        return f"Lab enquiry from {self.name}"


class MedicineEnquiry(EnquiryBase):
    class Meta(EnquiryBase.Meta):
        verbose_name = "medicine enquiry"
        verbose_name_plural = "medicine enquiries"

    def __str__(self):
        return f"Medicine enquiry from {self.name}"

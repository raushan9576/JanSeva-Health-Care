from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.utils.text import slugify


class Service(models.Model):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    description = models.TextField(blank=True)
    estimated_fee = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Enter a fee confirmed by the clinic.",
    )
    image = models.ImageField(
        upload_to="services/",
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"])
        ],
    )
    is_active = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]
        indexes = [
            models.Index(
                fields=["is_active", "display_order"],
                name="service_active_order_idx",
            ),
        ]

    def clean(self):
        super().clean()
        if not self.slug and self.name:
            self.slug = slugify(self.name)

    def __str__(self):
        return self.name


class LabDepartment(models.Model):
    name = models.CharField(max_length=150, unique=True, db_index=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class LabTest(models.Model):
    stable_code = models.CharField(max_length=100, unique=True)
    source_code = models.CharField(max_length=100, db_index=True)
    name = models.CharField(max_length=255, db_index=True)
    department = models.ForeignKey(
        LabDepartment,
        on_delete=models.PROTECT,
        related_name="tests",
        null=True,
        blank=True,
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Public price. Set only after verifying with the clinic.",
    )
    source_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    source_rate1 = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    sample_type = models.TextField(blank=True)
    container = models.CharField(max_length=255, blank=True)
    color = models.CharField(max_length=100, blank=True)
    method = models.TextField(blank=True)
    report_delivery_days = models.CharField(max_length=120, blank=True)
    processing_days = models.CharField(max_length=120, blank=True)
    source_centre = models.CharField(max_length=120, blank=True)
    test_centre = models.CharField(max_length=150, blank=True)
    outsourced_lab = models.CharField(max_length=200, blank=True)
    in_out_house = models.CharField(max_length=40, blank=True)
    sample_remarks = models.TextField(blank=True)
    test_category = models.CharField(max_length=20, blank=True)
    source_rows = models.JSONField(default=list, blank=True)
    is_verified = models.BooleanField(
        default=False,
        help_text="Only verified catalogue details may be shown publicly.",
    )
    is_available = models.BooleanField(
        default=False,
        help_text="Availability is shown only when the test is verified.",
    )
    is_independently_bookable = models.BooleanField(
        default=False,
        help_text="Enable only when the source or clinic confirms standalone ordering.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "stable_code"]
        indexes = [
            models.Index(
                fields=["is_active", "is_verified", "name"],
                name="labtest_active_verify_name_idx",
            ),
            models.Index(
                fields=["department", "is_active", "is_verified"],
                name="labtest_dept_active_verify_idx",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.source_code})"


class LabPackage(models.Model):
    source_package_id = models.CharField(max_length=80, unique=True)
    source_code = models.CharField(max_length=100, blank=True)
    name = models.CharField(max_length=255, db_index=True)
    tests = models.ManyToManyField(
        LabTest,
        blank=True,
        related_name="packages",
    )
    source_test_codes = models.JSONField(default=list, blank=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Public price. Set only after verifying with the clinic.",
    )
    source_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    source_rate1 = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    source_rows = models.JSONField(default=list, blank=True)
    is_verified = models.BooleanField(
        default=False,
        help_text="Only verified package details may be shown publicly.",
    )
    is_available = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "source_package_id"]
        indexes = [
            models.Index(
                fields=["is_active", "is_verified", "name"],
                name="labpackage_active_verified_idx",
            ),
        ]

    def __str__(self):
        return self.name

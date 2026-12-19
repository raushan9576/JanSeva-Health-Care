from django.contrib import admin
from django.utils.html import format_html

from .models import (
    Doctor,
    DoctorAvailabilityException,
    DoctorSchedule,
    DoctorScheduleBreak,
)


class DoctorScheduleInline(admin.TabularInline):
    model = DoctorSchedule
    extra = 0


@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "designation",
        "specialization",
        "experience_years",
        "slug",
        "consultation_fee",
        "display_order",
        "is_active",
        "updated_at",
    )
    list_filter = ("is_active", "specialization", "services")
    list_editable = ("is_active",)
    search_fields = ("name", "qualifications", "specialization", "slug")
    filter_horizontal = ("services",)
    inlines = [DoctorScheduleInline]
    readonly_fields = ("image_preview", "created_at", "updated_at")
    fieldsets = (
        (
            "Doctor profile",
            {
                "fields": (
                    "name",
                    "slug",
                    "qualifications",
                    "designation",
                    "specialization",
                    "procedures",
                    "previous_hospital_experience",
                    "experience_years",
                    "consultation_fee",
                    "image_preview",
                    "image",
                    "display_order",
                    "is_active",
                    "services",
                )
            },
        ),
        ("Account and timestamps", {"fields": ("user", "phone", "created_at", "updated_at")}),
    )
    list_per_page = 50

    @admin.display(description="Current portrait")
    def image_preview(self, doctor):
        if not doctor.image:
            return "No portrait uploaded."
        return format_html(
            '<img src="{}" alt="Illustrative stock portrait assigned to {}" '
            'style="max-width:180px;aspect-ratio:4/5;object-fit:cover;'
            'border-radius:12px;">',
            doctor.image.url,
            doctor.name,
        )


@admin.register(DoctorSchedule)
class DoctorScheduleAdmin(admin.ModelAdmin):
    list_display = (
        "doctor",
        "weekday",
        "start_time",
        "end_time",
        "slot_duration_minutes",
        "is_active",
    )
    list_filter = ("weekday", "is_active")
    search_fields = ("doctor__name",)
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50


@admin.register(DoctorScheduleBreak)
class DoctorScheduleBreakAdmin(admin.ModelAdmin):
    list_display = ("schedule", "label", "start_time", "end_time")
    search_fields = ("schedule__doctor__name", "label")
    list_filter = ("schedule__weekday",)


@admin.register(DoctorAvailabilityException)
class DoctorAvailabilityExceptionAdmin(admin.ModelAdmin):
    list_display = ("doctor", "date", "kind", "start_time", "end_time", "is_active")
    list_filter = ("kind", "is_active", "date")
    search_fields = ("doctor__name", "reason")
    date_hierarchy = "date"
    list_editable = ("is_active",)

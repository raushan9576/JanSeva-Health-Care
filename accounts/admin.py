from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import ClinicUser, PatientProfile


@admin.register(ClinicUser)
class ClinicUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Clinic access", {"fields": ("role",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Clinic access", {"fields": ("role",)}),
    )
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "role",
        "is_staff",
        "is_active",
    )
    list_filter = UserAdmin.list_filter + ("role",)
    search_fields = ("username", "email", "first_name", "last_name")
    list_per_page = 50


@admin.register(PatientProfile)
class PatientProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone", "date_of_birth", "updated_at")
    list_filter = ("gender", "updated_at")
    search_fields = ("user__username", "user__first_name", "user__last_name", "phone")
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50

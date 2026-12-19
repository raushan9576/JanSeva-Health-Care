from django.contrib import admin
from django import forms
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import path

from .lab_import import import_lab_workbook
from .models import LabDepartment, LabPackage, LabTest, Service


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "estimated_fee", "is_active")
    list_filter = ("is_active",)
    list_editable = ("is_active",)
    search_fields = ("name", "slug", "description")
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50


class LabWorkbookImportForm(forms.Form):
    workbook = forms.FileField(
        label="Excel workbook",
        help_text="Upload an .xlsx workbook with the DOS diagnostic catalogue.",
    )

    def clean_workbook(self):
        workbook = self.cleaned_data["workbook"]
        if not workbook.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("Upload an .xlsx workbook.")
        if workbook.size > 10 * 1024 * 1024:
            raise forms.ValidationError("The workbook must be 10 MB or smaller.")
        return workbook


@admin.register(LabDepartment)
class LabDepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active")
    list_editable = ("is_active",)
    search_fields = ("name",)
    list_per_page = 50


class LabWorkbookImportAdminMixin:
    import_permission_codenames = (
        "services.add_labtest",
        "services.change_labtest",
        "services.add_labpackage",
        "services.change_labpackage",
        "services.add_labdepartment",
        "services.change_labdepartment",
    )

    def import_view(self, request):
        if not request.user.is_superuser and not all(
            request.user.has_perm(permission)
            for permission in self.import_permission_codenames
        ):
            raise PermissionDenied

        result = None
        form = LabWorkbookImportForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            try:
                result = import_lab_workbook(form.cleaned_data["workbook"]).as_dict()
            except ValueError as error:
                form.add_error("workbook", str(error))

        context = {
            **self.admin_site.each_context(request),
            "title": "Import laboratory catalogue",
            "opts": self.model._meta,
            "form": form,
            "result": result,
        }
        return render(request, "admin/services/labtest/import.html", context)


@admin.register(LabTest)
class LabTestAdmin(LabWorkbookImportAdminMixin, admin.ModelAdmin):
    list_display = (
        "name",
        "source_code",
        "department",
        "is_verified",
        "is_available",
        "is_independently_bookable",
        "is_active",
    )
    list_filter = (
        "is_active",
        "is_verified",
        "is_available",
        "is_independently_bookable",
        "department",
    )
    list_editable = (
        "is_verified",
        "is_available",
        "is_independently_bookable",
        "is_active",
    )
    search_fields = ("name", "source_code", "stable_code", "department__name")
    readonly_fields = ("stable_code", "source_rows", "created_at", "updated_at")
    list_select_related = ("department",)
    list_per_page = 50
    change_list_template = "admin/services/labtest/change_list.html"
    fieldsets = (
        (
            "Catalogue details",
            {
                "fields": (
                    "name",
                    "source_code",
                    "stable_code",
                    "department",
                    "is_independently_bookable",
                    "is_active",
                )
            },
        ),
        (
            "Verified public information",
            {
                "fields": (
                    "is_verified",
                    "is_available",
                    "price",
                    "sample_type",
                    "container",
                    "color",
                    "method",
                    "report_delivery_days",
                    "processing_days",
                    "sample_remarks",
                )
            },
        ),
        (
            "Unverified source information",
            {
                "fields": (
                    "source_rate",
                    "source_rate1",
                    "source_centre",
                    "test_centre",
                    "outsourced_lab",
                    "in_out_house",
                    "test_category",
                    "source_rows",
                )
            },
        ),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    def get_urls(self):
        urls = super().get_urls()
        import_url = self.admin_site.admin_view(self.import_view)
        return [
            path("import/", import_url, name="services_labtest_import"),
            *urls,
        ]


@admin.register(LabPackage)
class LabPackageAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "source_package_id",
        "is_verified",
        "is_available",
        "is_active",
    )
    list_filter = ("is_active", "is_verified", "is_available")
    list_editable = ("is_verified", "is_available", "is_active")
    search_fields = ("name", "source_package_id", "source_code", "tests__name")
    autocomplete_fields = ("tests",)
    readonly_fields = (
        "source_test_codes",
        "source_rows",
        "created_at",
        "updated_at",
    )
    list_per_page = 50
    fieldsets = (
        (
            "Package details",
            {
                "fields": (
                    "name",
                    "source_package_id",
                    "source_code",
                    "tests",
                    "is_active",
                )
            },
        ),
        (
            "Verified public information",
            {
                "fields": (
                    "is_verified",
                    "is_available",
                    "price",
                )
            },
        ),
        (
            "Unverified source information",
            {"fields": ("source_rate", "source_rate1", "source_rows")},
        ),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )


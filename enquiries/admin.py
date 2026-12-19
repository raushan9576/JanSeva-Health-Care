from django.contrib import admin

from .models import LabEnquiry, MedicineEnquiry


@admin.register(LabEnquiry)
class LabEnquiryAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "selected_item", "status", "created_at")
    list_filter = ("status", "privacy_accepted", "created_at")
    list_editable = ("status",)
    search_fields = ("name", "phone", "selected_item", "details")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    list_per_page = 50

    def has_add_permission(self, request):
        return False


@admin.register(MedicineEnquiry)
class MedicineEnquiryAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "privacy_accepted", "created_at")
    list_filter = ("privacy_accepted", "created_at")
    search_fields = ("name", "phone", "details")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    list_per_page = 50

    def has_add_permission(self, request):
        return False

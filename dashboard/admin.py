from django.contrib import admin

from .models import ClinicSettings, Notification, WebsiteContent

admin.site.site_header = "Jan Seva Health Care administration"
admin.site.site_title = "Clinic administration"
admin.site.index_title = "Clinic management"


@admin.register(ClinicSettings)
class ClinicSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "clinic_name",
        "clinic_name_hindi",
        "opening_time",
        "closing_time",
        "updated_at",
    )
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50

    def has_add_permission(self, request):
        return not ClinicSettings.objects.exists()


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "category", "is_read", "created_at")
    list_filter = ("category", "is_read", "created_at")
    search_fields = ("title", "message", "user__username")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    list_per_page = 50


@admin.register(WebsiteContent)
class WebsiteContentAdmin(admin.ModelAdmin):
    list_display = ("section", "heading", "is_active", "updated_at")
    list_filter = ("section", "is_active")
    list_editable = ("is_active",)
    search_fields = ("heading", "body")
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 30

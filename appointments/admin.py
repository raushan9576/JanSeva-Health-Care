from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction

from dashboard.models import Notification

from .models import Appointment


def transition_selected(modeladmin, request, queryset, new_status, allowed_statuses):
    selected_count = queryset.count()
    with transaction.atomic():
        eligible = list(
            queryset.filter(status__in=allowed_statuses).select_for_update()
        )
        updated_count = 0
        for appointment in eligible:
            try:
                appointment.transition_to(new_status)
            except ValidationError:
                continue
            Notification.objects.create(
                user=appointment.patient.user,
                category=Notification.Category.APPOINTMENT,
                title="Appointment status updated",
                message=(
                    f"Your appointment request {appointment.reference} is now "
                    f"{appointment.get_status_display()}."
                ),
            )
            modeladmin.log_change(
                request,
                appointment,
                f"Appointment status changed to {appointment.get_status_display()}.",
            )
            updated_count += 1

    skipped = selected_count - updated_count
    if updated_count:
        modeladmin.message_user(
            request,
            f"{updated_count} appointment(s) updated to "
            f"{Appointment.Status(new_status).label}.",
            level=messages.SUCCESS,
        )
    if skipped:
        modeladmin.message_user(
            request,
            f"{skipped} appointment(s) could not make that status transition.",
            level=messages.WARNING,
        )


@admin.action(description="Confirm selected pending appointments")
def confirm_appointments(modeladmin, request, queryset):
    transition_selected(
        modeladmin,
        request,
        queryset,
        Appointment.Status.CONFIRMED,
        [Appointment.Status.PENDING],
    )


@admin.action(description="Reject selected pending appointments")
def reject_appointments(modeladmin, request, queryset):
    transition_selected(
        modeladmin,
        request,
        queryset,
        Appointment.Status.REJECTED,
        [Appointment.Status.PENDING],
    )


@admin.action(description="Cancel selected pending/confirmed appointments")
def cancel_appointments(modeladmin, request, queryset):
    transition_selected(
        modeladmin,
        request,
        queryset,
        Appointment.Status.CANCELLED,
        [Appointment.Status.PENDING, Appointment.Status.CONFIRMED],
    )


@admin.action(description="Mark selected confirmed appointments completed")
def complete_appointments(modeladmin, request, queryset):
    transition_selected(
        modeladmin,
        request,
        queryset,
        Appointment.Status.COMPLETED,
        [Appointment.Status.CONFIRMED],
    )


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "appointment_date",
        "start_time",
        "patient",
        "doctor",
        "service",
        "consultation_fee_at_booking",
        "status",
    )
    list_filter = ("status", "doctor", "appointment_date")
    search_fields = (
        "reference",
        "patient__user__username",
        "patient__user__first_name",
        "patient__user__last_name",
        "patient__user__email",
        "patient__phone",
        "doctor__name",
        "reason",
    )
    readonly_fields = (
        "reference",
        "reserved_slot",
        "consultation_fee_at_booking",
        "status",
        "created_at",
        "updated_at",
    )
    actions = (
        confirm_appointments,
        reject_appointments,
        cancel_appointments,
        complete_appointments,
    )
    date_hierarchy = "appointment_date"
    list_select_related = ("patient__user", "doctor", "service")
    list_per_page = 50

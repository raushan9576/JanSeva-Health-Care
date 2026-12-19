import csv

from django.contrib import messages
from django.contrib.admin.models import LogEntry
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import StreamingHttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from accounts.models import PatientProfile
from appointments.models import Appointment
from doctors.models import Doctor
from .decorators import clinic_admin_required
from .forms import AppointmentReportFilterForm
from .models import Notification


def _has_permission(user, permission):
    return user.is_superuser or user.has_perm(permission)


@clinic_admin_required
@require_GET
def dashboard_home(request):
    user = request.user
    permissions = {
        "patients": _has_permission(user, "accounts.view_patientprofile"),
        "doctors": _has_permission(user, "doctors.view_doctor"),
        "schedules": _has_permission(user, "doctors.view_doctorschedule"),
        "appointments": _has_permission(user, "appointments.view_appointment"),
        "services": _has_permission(user, "services.view_service"),
        "lab_enquiries": _has_permission(user, "enquiries.view_labenquiry"),
        "medicine_enquiries": _has_permission(
            user, "enquiries.view_medicineenquiry"
        ),
        "clinic_settings": _has_permission(user, "dashboard.view_clinicsettings"),
        "website_content": _has_permission(user, "dashboard.view_websitecontent"),
        "notifications": _has_permission(user, "dashboard.view_notification"),
    }

    stats = {}
    if permissions["patients"]:
        stats["total_patients"] = PatientProfile.objects.count()
    if permissions["doctors"]:
        stats["total_doctors"] = Doctor.objects.count()

    today_appointments = []
    status_breakdown = []
    if permissions["appointments"]:
        today = timezone.localdate()
        appointments = Appointment.objects.all()
        stats.update(
            {
                "total_appointments": appointments.count(),
                "pending_appointments": appointments.filter(
                    status=Appointment.Status.PENDING
                ).count(),
                "confirmed_appointments": appointments.filter(
                    status=Appointment.Status.CONFIRMED
                ).count(),
                "completed_appointments": appointments.filter(
                    status=Appointment.Status.COMPLETED
                ).count(),
                "cancelled_appointments": appointments.filter(
                    status=Appointment.Status.CANCELLED
                ).count(),
                "today_appointments": appointments.filter(
                    appointment_date=today
                ).count(),
            }
        )
        today_appointments = (
            appointments.filter(appointment_date=today)
            .select_related("doctor", "patient__user")
            .order_by("start_time")
        )
        status_breakdown = list(
            appointments.values("status")
            .annotate(total=Count("pk"))
            .order_by("status")
        )
        total = stats["total_appointments"]
        for item in status_breakdown:
            item["label"] = Appointment.Status(item["status"]).label
            item["percentage"] = round(item["total"] * 100 / total) if total else 0

    permission_models = set()
    for permission in user.get_all_permissions():
        app_label, codename = permission.split(".", 1)
        if codename.startswith(("view_", "add_", "change_", "delete_")):
            permission_models.add((app_label, codename.split("_", 1)[1]))
    activity_filter = Q()
    for app_label, model_name in permission_models:
        activity_filter |= Q(
            content_type__app_label=app_label,
            content_type__model=model_name,
        )
    activity = (
        LogEntry.objects.select_related("user", "content_type")
        .filter(activity_filter)
        .order_by("-action_time")[:10]
    )

    module_links = [
        ("Patients", "patients", "admin:accounts_patientprofile_changelist"),
        ("Doctors", "doctors", "admin:doctors_doctor_changelist"),
        ("Doctor schedules", "schedules", "admin:doctors_doctorschedule_changelist"),
        ("Appointments", "appointments", "admin:appointments_appointment_changelist"),
        ("Medical services", "services", "admin:services_service_changelist"),
        ("Lab enquiries", "lab_enquiries", "admin:enquiries_labenquiry_changelist"),
        (
            "Medicine enquiries",
            "medicine_enquiries",
            "admin:enquiries_medicineenquiry_changelist",
        ),
        ("Clinic settings", "clinic_settings", "admin:dashboard_clinicsettings_changelist"),
        ("Website content", "website_content", "admin:dashboard_websitecontent_changelist"),
        ("Notifications", "notifications", "admin:dashboard_notification_changelist"),
    ]
    modules = [
        {"label": label, "url": reverse(url_name)}
        for label, permission_key, url_name in module_links
        if permissions[permission_key]
    ]
    can_view_reports = permissions["appointments"]
    if can_view_reports:
        modules.append(
            {"label": "Appointment reports", "url": reverse("clinic_admin:reports")}
        )

    return render(
        request,
        "dashboard/admin_dashboard.html",
        {
            "stats": stats,
            "permissions": permissions,
            "modules": modules,
            "today_appointments": today_appointments,
            "status_breakdown": status_breakdown,
            "activity": activity,
            "can_view_patient_names": permissions["patients"],
            "unread_notifications": (
                Notification.objects.filter(is_read=False).count()
                if permissions["notifications"]
                else None
            ),
            "active_admin_nav": "dashboard",
        },
    )


class _CsvEcho:
    def write(self, value):
        return value


def _safe_csv_value(value):
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{text}"
    return text


@clinic_admin_required
@require_GET
def appointment_reports(request):
    if not _has_permission(request.user, "appointments.view_appointment"):
        raise PermissionDenied

    form = AppointmentReportFilterForm(request.GET)
    appointments = Appointment.objects.select_related("doctor").order_by(
        "appointment_date",
        "start_time",
    )
    if form.is_valid():
        if form.cleaned_data["from_date"]:
            appointments = appointments.filter(
                appointment_date__gte=form.cleaned_data["from_date"]
            )
        if form.cleaned_data["to_date"]:
            appointments = appointments.filter(
                appointment_date__lte=form.cleaned_data["to_date"]
            )
        if form.cleaned_data["status"]:
            appointments = appointments.filter(
                status=form.cleaned_data["status"]
            )
    else:
        appointments = appointments.none()

    if request.GET.get("export") == "csv":
        if not form.is_valid():
            messages.error(request, "Correct the report filters before exporting.")
            return render(
                request,
                "dashboard/reports.html",
                {"form": form, "result_count": 0, "active_admin_nav": "reports"},
                status=400,
            )
        writer = csv.writer(_CsvEcho())

        def rows():
            yield writer.writerow(
                [
                    "Booking reference",
                    "Date",
                    "Start time",
                    "Doctor",
                    "Status",
                    "Request created",
                ]
            )
            for appointment in appointments.iterator(chunk_size=500):
                yield writer.writerow(
                    [
                        _safe_csv_value(appointment.reference),
                        appointment.appointment_date.isoformat(),
                        appointment.start_time.strftime("%H:%M"),
                        _safe_csv_value(appointment.doctor.name),
                        _safe_csv_value(appointment.get_status_display()),
                        timezone.localtime(appointment.created_at).isoformat(),
                    ]
                )

        response = StreamingHttpResponse(
            rows(),
            content_type="text/csv; charset=utf-8",
        )
        response["Content-Disposition"] = (
            'attachment; filename="janseva-appointment-report.csv"'
        )
        return response

    return render(
        request,
        "dashboard/reports.html",
        {
            "form": form,
            "result_count": appointments.count(),
            "active_admin_nav": "reports",
        },
    )

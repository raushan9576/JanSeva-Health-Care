from datetime import datetime, time

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.decorators import patient_required
from accounts.models import PatientProfile
from dashboard.models import ClinicSettings, Notification
from doctors.models import Doctor, DoctorSchedule

from .forms import AppointmentBookingForm, AppointmentFilterForm
from .models import Appointment
from .slots import available_slots_for, schedule_for_slot


def _patient_profile(request):
    return get_object_or_404(
        PatientProfile.objects.select_related("user"),
        user=request.user,
    )


def _render_booking(request, form, status=200):
    clinic_settings = ClinicSettings.objects.filter(pk=1).first()
    return render(
        request,
        "appointments/booking.html",
        {
            "form": form,
            "clinic_opening_time": (
                clinic_settings.opening_time
                if clinic_settings and clinic_settings.opening_time
                else time(7, 0)
            ),
            "clinic_closing_time": (
                clinic_settings.closing_time
                if clinic_settings and clinic_settings.closing_time
                else time(19, 0)
            ),
        },
        status=status,
    )


@patient_required
def history(request):
    patient = _patient_profile(request)
    appointments = (
        Appointment.objects.select_related("doctor", "schedule", "service")
        .filter(patient=patient)
        .order_by("-appointment_date", "-start_time")
    )
    filter_form = AppointmentFilterForm(request.GET)
    if filter_form.is_valid():
        query = filter_form.cleaned_data["query"]
        if query:
            appointments = appointments.filter(
                Q(reference__icontains=query)
                | Q(doctor__name__icontains=query)
                | Q(service__name__icontains=query)
            )
        if filter_form.cleaned_data["status"]:
            appointments = appointments.filter(
                status=filter_form.cleaned_data["status"]
            )
        if filter_form.cleaned_data["from_date"]:
            appointments = appointments.filter(
                appointment_date__gte=filter_form.cleaned_data["from_date"]
            )
        if filter_form.cleaned_data["to_date"]:
            appointments = appointments.filter(
                appointment_date__lte=filter_form.cleaned_data["to_date"]
            )
    else:
        appointments = appointments.none()
    page = Paginator(appointments, 10).get_page(request.GET.get("page"))
    filter_query = request.GET.copy()
    filter_query.pop("page", None)
    return render(
        request,
        "appointments/history.html",
        {
            "appointments": page,
            "filter_form": filter_form,
            "patient_profile": patient,
            "active_portal_nav": "appointments",
            "unread_notification_count": Notification.objects.filter(
                user=request.user,
                is_read=False,
            ).count(),
            "filter_query_string": filter_query.urlencode(),
        },
    )


@patient_required
@require_GET
def available_slots(request):
    doctor_value = request.GET.get("doctor", "")
    appointment_date = parse_date(request.GET.get("date", ""))
    try:
        doctor_id = int(doctor_value)
    except (TypeError, ValueError):
        return JsonResponse(
            {"slots": [], "error": "Select a valid doctor."},
            status=400,
        )
    if appointment_date is None:
        return JsonResponse(
            {"slots": [], "error": "Select a valid appointment date."},
            status=400,
        )

    doctor = Doctor.objects.filter(pk=doctor_id, is_active=True).first()
    if doctor is None:
        return JsonResponse(
            {"slots": [], "error": "The selected doctor is unavailable."},
            status=404,
        )

    slots = available_slots_for(doctor, appointment_date)
    if slots:
        message = f"{len(slots)} available time slot(s)."
    elif appointment_date < timezone.localdate():
        message = "This date has passed. Choose today or a future date."
    elif not DoctorSchedule.objects.filter(
        doctor=doctor,
        weekday=appointment_date.weekday(),
        is_active=True,
    ).exists():
        message = "No active doctor schedule is configured for the selected date."
    elif doctor.availability_exceptions.filter(
        date=appointment_date,
        is_active=True,
        start_time__isnull=True,
    ).exists():
        message = "This doctor is unavailable on the selected date."
    else:
        message = (
            "No appointment times are currently available. All remaining slots "
            "may be booked or blocked by a break or leave."
        )
    return JsonResponse(
        {
            "slots": [
                {
                    "value": slot.strftime("%H:%M"),
                    "label": slot.strftime("%I:%M %p").lstrip("0"),
                }
                for slot in slots
            ],
            "message": message,
        }
    )


@patient_required
@require_http_methods(["GET", "POST"])
def book(request):
    initial = {
        "doctor": request.GET.get("doctor", ""),
        "appointment_date": request.GET.get("date", ""),
    }
    form = AppointmentBookingForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
    )
    if request.method == "GET":
        return _render_booking(request, form)
    if not form.is_valid():
        return _render_booking(request, form, status=400)

    appointment_date = form.cleaned_data["appointment_date"]
    start_time = datetime.strptime(
        form.cleaned_data["start_time"],
        "%H:%M",
    ).time()
    try:
        with transaction.atomic():
            doctor = (
                Doctor.objects.select_for_update()
                .filter(
                    pk=form.cleaned_data["doctor"].pk,
                    is_active=True,
                )
                .first()
            )
            if doctor is None:
                form.add_error("doctor", "The selected doctor is unavailable.")
                return _render_booking(request, form, status=409)

            schedules = list(
                DoctorSchedule.objects.select_for_update()
                .filter(
                    doctor=doctor,
                    weekday=appointment_date.weekday(),
                    is_active=True,
                )
                .order_by("start_time")
            )
            if start_time not in available_slots_for(doctor, appointment_date):
                form.add_error(
                    "start_time",
                    "This slot is no longer available. Choose another time.",
                )
                return _render_booking(request, form, status=409)

            schedule = schedule_for_slot(
                schedules,
                appointment_date,
                start_time,
            )
            if schedule is None:
                form.add_error(
                    "start_time",
                    "The selected time is outside the doctor's active schedule.",
                )
                return _render_booking(request, form, status=409)

            appointment = Appointment(
                patient=_patient_profile(request),
                doctor=doctor,
                schedule=schedule,
                appointment_date=appointment_date,
                start_time=start_time,
                reason=form.cleaned_data["reason"],
                consultation_fee_at_booking=doctor.consultation_fee,
            )
            appointment.save()
    except IntegrityError:
        form.add_error(
            "start_time",
            "This slot was just booked. Please choose another available time.",
        )
        return _render_booking(request, form, status=409)
    except ValidationError as error:
        if "reserved_slot" not in getattr(error, "message_dict", {}):
            raise
        form.add_error(
            "start_time",
            "This slot was just booked. Please choose another available time.",
        )
        return _render_booking(request, form, status=409)

    messages.success(
        request,
        f"Your appointment request was saved. Reference: {appointment.reference}",
    )
    return redirect("appointments:detail", pk=appointment.pk)


@patient_required
def detail(request, pk):
    patient = _patient_profile(request)
    appointment = get_object_or_404(
        Appointment.objects.select_related("doctor", "schedule", "service"),
        pk=pk,
        patient=patient,
    )
    return render(
        request,
        "appointments/detail.html",
        {
            "appointment": appointment,
            "patient_profile": patient,
            "active_portal_nav": "appointments",
            "unread_notification_count": Notification.objects.filter(
                user=request.user,
                is_read=False,
            ).count(),
        },
    )


@patient_required
def receipt(request, pk):
    appointment = get_object_or_404(
        Appointment.objects.select_related("doctor", "schedule", "service"),
        pk=pk,
        patient=_patient_profile(request),
    )
    return render(
        request,
        "appointments/receipt.html",
        {"appointment": appointment},
    )


@patient_required
def receipt_download(request, pk):
    appointment = get_object_or_404(
        Appointment.objects.select_related("doctor", "schedule", "service"),
        pk=pk,
        patient=_patient_profile(request),
    )
    content = render_to_string(
        "appointments/receipt_download.html",
        {"appointment": appointment},
        request=request,
    )
    response = HttpResponse(content, content_type="text/html; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="appointment-{appointment.reference}.html"'
    )
    return response


@patient_required
@require_POST
def cancel(request, pk):
    patient = _patient_profile(request)
    with transaction.atomic():
        appointment = get_object_or_404(
            Appointment.objects.select_for_update(),
            pk=pk,
            patient=patient,
        )
        if not appointment.can_patient_cancel:
            messages.error(
                request,
                "This appointment can no longer be cancelled online.",
            )
        else:
            appointment.transition_to(Appointment.Status.CANCELLED)
            messages.success(
                request,
                f"Appointment {appointment.reference} was cancelled.",
            )
    return redirect("appointments:history")

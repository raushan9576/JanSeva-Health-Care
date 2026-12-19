from datetime import time
import re

from django.contrib import messages
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from dashboard.models import ClinicSettings, WebsiteContent
from doctors.models import Doctor, DoctorSchedule
from enquiries.forms import ClinicEnquiryForm
from services.models import Service


def home_context(enquiry_form=None):
    clinic_settings = ClinicSettings.objects.filter(pk=1).first()
    if clinic_settings:
        phone_numbers = [
            phone.strip()
            for phone in (
                clinic_settings.primary_phone,
                clinic_settings.secondary_phone,
                clinic_settings.tertiary_phone,
            )
            if phone.strip()
        ]
        address = clinic_settings.address
        email = clinic_settings.email
        clinic_name = clinic_settings.clinic_name or "Jan Seva Health Care"
        clinic_name_hindi = clinic_settings.clinic_name_hindi
        opening_time = clinic_settings.opening_time or time(7, 0)
        closing_time = clinic_settings.closing_time or time(19, 0)
    else:
        phone_numbers = []
        address = ""
        email = ""
        clinic_name = "Jan Seva Health Care"
        clinic_name_hindi = "जन सेवा हेल्थ केयर"
        opening_time, closing_time = time(7, 0), time(19, 0)
    hours = f"{_format_clinic_time(opening_time)} – {_format_clinic_time(closing_time)}"
    whatsapp_number = whatsapp_contact_number(phone_numbers)
    lab_enquiry_form = ClinicEnquiryForm(
        initial={"category": ClinicEnquiryForm.Category.LAB}
    )
    medicine_enquiry_form = ClinicEnquiryForm(
        initial={"category": ClinicEnquiryForm.Category.MEDICINE}
    )
    if enquiry_form is not None:
        if enquiry_form.data.get("category") == ClinicEnquiryForm.Category.LAB:
            lab_enquiry_form = enquiry_form
        else:
            medicine_enquiry_form = enquiry_form

    return {
        "clinic": {
            "name": clinic_name,
            "name_hindi": clinic_name_hindi,
            "address": address,
            "hours": hours,
            "email": email,
            "phones": phone_numbers,
            "whatsapp_number": whatsapp_number,
            "opening_time": opening_time,
            "closing_time": closing_time,
            "consultation_fee": (
                Doctor.objects.filter(is_active=True)
                .exclude(consultation_fee__isnull=True)
                .values_list("consultation_fee", flat=True)
                .first()
            ),
        },
        "website_content": {
            item.section: item
            for item in WebsiteContent.objects.filter(is_active=True)
        },
        "whatsapp_message": (
            "Hello, I am contacting Jan Seva Health Care."
        ),
        "doctors": active_doctors(),
        "services": Service.objects.filter(is_active=True),
        "lab_categories": [
            "Lab test enquiries",
            "Test information",
            "Report questions",
        ],
        "lab_enquiry_form": lab_enquiry_form,
        "medicine_enquiry_form": medicine_enquiry_form,
    }


def whatsapp_contact_number(phone_numbers):
    if not phone_numbers:
        return ""
    whatsapp_digits = re.sub(r"\D", "", phone_numbers[0])
    return (
        whatsapp_digits
        if whatsapp_digits.startswith("91")
        else f"91{whatsapp_digits}"
    )


def active_doctors():
    return Doctor.objects.filter(is_active=True).prefetch_related(
        Prefetch(
            "schedules",
            queryset=DoctorSchedule.objects.filter(
                is_active=True,
                slot_duration_minutes__isnull=False,
            ),
        ),
        Prefetch(
            "services",
            queryset=Service.objects.filter(is_active=True),
        ),
    )


def _format_clinic_time(value):
    format_string = "%I %p" if value.minute == 0 else "%I:%M %p"
    return value.strftime(format_string).lstrip("0")


def home(request):
    return render(request, "core/home.html", home_context())


def doctor_list(request):
    search_query = request.GET.get("q", "").strip()[:100]
    selected_specialization = request.GET.get("specialization", "").strip()[:120]
    doctors = active_doctors()
    if search_query:
        doctors = doctors.filter(
            Q(name__icontains=search_query)
            | Q(qualifications__icontains=search_query)
            | Q(specialization__icontains=search_query)
            | Q(
                services__is_active=True,
                services__name__icontains=search_query,
            )
        ).distinct()
    if selected_specialization:
        doctors = doctors.filter(
            specialization__iexact=selected_specialization
        ).distinct()

    specializations = (
        Doctor.objects.filter(is_active=True)
        .exclude(specialization="")
        .order_by("specialization")
        .values_list("specialization", flat=True)
        .distinct()
    )
    return render(
        request,
        "doctors/list.html",
        {
            "doctors": doctors,
            "search_query": search_query,
            "selected_specialization": selected_specialization,
            "specializations": specializations,
        },
    )


def doctor_detail(request, slug):
    doctor = get_object_or_404(active_doctors(), slug=slug)
    clinic_settings = ClinicSettings.objects.filter(pk=1).first()
    opening_time = (
        clinic_settings.opening_time
        if clinic_settings and clinic_settings.opening_time
        else time(7, 0)
    )
    closing_time = (
        clinic_settings.closing_time
        if clinic_settings and clinic_settings.closing_time
        else time(19, 0)
    )
    return render(
        request,
        "doctors/detail.html",
        {
            "doctor": doctor,
            "clinic": {
                "name": (
                    clinic_settings.clinic_name
                    if clinic_settings
                    else "Jan Seva Health Care"
                ),
                "hours": (
                    f"{_format_clinic_time(opening_time)} – "
                    f"{_format_clinic_time(closing_time)}"
                ),
            },
        },
    )


def service_list(request):
    search_query = request.GET.get("q", "").strip()[:100]
    selected_doctor = request.GET.get("doctor", "").strip()[:170]
    services = Service.objects.filter(is_active=True).prefetch_related(
        Prefetch(
            "doctors",
            queryset=Doctor.objects.filter(is_active=True).order_by("name"),
        )
    )
    if search_query:
        services = services.filter(
            Q(name__icontains=search_query) | Q(description__icontains=search_query)
        )
    if selected_doctor:
        services = services.filter(
            doctors__slug=selected_doctor,
            doctors__is_active=True,
        ).distinct()

    doctors = Doctor.objects.filter(is_active=True).order_by("name")
    return render(
        request,
        "services/list.html",
        {
            "services": services,
            "doctors": doctors,
            "search_query": search_query,
            "selected_doctor": selected_doctor,
        },
    )


def service_detail(request, slug):
    service = get_object_or_404(
        Service.objects.filter(is_active=True).prefetch_related(
            Prefetch(
                "doctors",
                queryset=Doctor.objects.filter(is_active=True).order_by("name"),
            )
        ),
        slug=slug,
    )
    return render(request, "services/detail.html", {"service": service})


def submit_enquiry(request):
    if request.method != "POST":
        return redirect("home")

    enquiry_form = ClinicEnquiryForm(request.POST)
    if enquiry_form.is_valid():
        category = enquiry_form.cleaned_data["category"]
        enquiry_form.save()
        messages.success(
            request,
            "Your enquiry was received. Clinic contact details are unverified.",
        )
        section = (
            "lab-services"
            if category == ClinicEnquiryForm.Category.LAB
            else "medicine-enquiry"
        )
        return redirect(f"{reverse('home')}#{section}")

    messages.error(request, "Please review the enquiry form and correct the errors.")
    return render(
        request,
        "core/home.html",
        home_context(enquiry_form=enquiry_form),
        status=400,
    )

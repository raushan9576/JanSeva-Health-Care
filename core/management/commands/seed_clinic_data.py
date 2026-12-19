from datetime import time
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils.text import slugify

from dashboard.models import ClinicSettings
from doctors.models import Doctor
from services.models import Service


DOCTORS = [
    {
        "name": "Dr. Jayshankar PD. Gupta",
        "qualifications": "MBBS, MD Medicine, PMCH, Patna",
        "designation": "Consultant & Physician",
        "specialization": "General Physician & Pediatrician",
        "previous_hospital_experience": "Ex-Resident Dr. RML Hospital, New Delhi",
        "experience_years": 15,
    },
    {
        "name": "Dr. Amitesh Chaudhary",
        "qualifications": "MBBS, MS (ENT)",
        "designation": "ENT Specialist",
        "specialization": "ENT Specialist",
        "procedures": (
            "Micro Ear Surgery, Endoscopic Nasal and Ear Surgery\n"
            "Head Neck Surgery, Laser ENT Surgery\n"
            "Micro Laryngeal Surgery"
        ),
        "previous_hospital_experience": "Paras HMRI Patna",
        "experience_years": 15,
    },
    {
        "name": "Major Dr. Yugun Prakash Singh",
        "qualifications": "MBBS, MD (PAT)",
        "specialization": "General Physician",
        "previous_hospital_experience": "Ex-AMC Officer",
        "experience_years": 12,
    },
    {
        "name": "Dr. Nidhi More",
        "qualifications": "MBBS, PG DMCH",
        "specialization": "Gynaecology",
        "previous_hospital_experience": "Ex-RMO NTPC Ranchi",
        "experience_years": 7,
    },
    {
        "name": "Dr. Megha Saha",
        "qualifications": "MBBS",
        "specialization": "Gynaecology",
        "previous_hospital_experience": (
            "Ex-CMO Dr. RML Hospital, New Delhi\n"
            "Ex-CMO Sir Gangaram Hospital, New Delhi"
        ),
        "experience_years": 7,
    },
]

SERVICE_CATEGORIES = [
    "Diabetes Care",
    "Hair Fall",
    "Thyroid",
    "Kidney Stone",
    "Chest and Heart Diseases",
    "ENT Diseases",
    "Child Diseases",
    "Women's Health",
]


class Command(BaseCommand):
    help = (
        "Safely add Jan Seva doctor profiles, service categories, and clinic "
        "hours. Does not create appointment slots."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Overwrite clinic-admin edits with the supplied clinic facts.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        created_count = 0
        updated_count = 0
        skipped_count = 0
        created_service_count = 0

        for order, profile in enumerate(DOCTORS, start=1):
            name = profile["name"]
            slug = slugify(name)
            candidates = list(
                Doctor.objects.select_for_update().filter(
                    Q(name__iexact=name) | Q(slug=slug)
                )[:2]
            )
            if len(candidates) > 1:
                raise CommandError(
                    f"Multiple doctor records match {name!r}; resolve duplicates "
                    "before running this command."
                )

            if candidates:
                doctor = candidates[0]
                if not options["force"]:
                    skipped_count += 1
                    continue
                updated_count += 1
            else:
                doctor = Doctor(name=name, slug=slug, is_active=True)
                created_count += 1

            doctor.name = name
            doctor.qualifications = profile["qualifications"]
            doctor.designation = profile.get("designation", "")
            doctor.specialization = profile["specialization"]
            doctor.procedures = profile.get("procedures", "")
            doctor.previous_hospital_experience = profile[
                "previous_hospital_experience"
            ]
            doctor.experience_years = profile["experience_years"]
            doctor.consultation_fee = Decimal("500.00")
            doctor.display_order = order
            doctor.save()

        for order, name in enumerate(SERVICE_CATEGORIES, start=1):
            service, created = Service.objects.get_or_create(
                name=name,
                defaults={
                    "slug": slugify(name),
                    "is_active": True,
                    "display_order": order,
                },
            )
            if created:
                created_service_count += 1

        clinic, clinic_created = ClinicSettings.objects.get_or_create(
            pk=1,
            defaults={
                "clinic_name": "Jan Seva Health Care",
                "clinic_name_hindi": "जन सेवा हेल्थ केयर",
                "opening_time": time(7, 0),
                "closing_time": time(19, 0),
            },
        )
        if options["force"] and not clinic_created:
            clinic.clinic_name = "Jan Seva Health Care"
            clinic.clinic_name_hindi = "जन सेवा हेल्थ केयर"
            clinic.opening_time = time(7, 0)
            clinic.closing_time = time(19, 0)
            clinic.save()
        elif not clinic_created:
            skipped_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Clinic data saved: {created_count} doctors created, "
                f"{updated_count} updated, {created_service_count} service "
                f"categories created, {skipped_count} existing doctor/clinic "
                "records preserved."
            )
        )
        self.stdout.write(
            "No doctor-specific schedules were created. Configure confirmed "
            "working days and slot durations in Django Admin before booking."
        )

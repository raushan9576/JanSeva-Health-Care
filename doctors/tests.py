from io import BytesIO
import tempfile
from datetime import time
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import ClinicUser

from .models import (
    Doctor,
    DoctorAvailabilityException,
    DoctorSchedule,
    DoctorScheduleBreak,
)


class DoctorModelTests(TestCase):
    def test_doctor_supports_decimal_fee_and_image_upload_field(self):
        doctor = Doctor(
            name="Clinic Doctor",
            slug="clinic-doctor",
            consultation_fee=Decimal("425.50"),
        )

        self.assertEqual(doctor.consultation_fee, Decimal("425.50"))
        self.assertEqual(doctor._meta.get_field("image").upload_to, "doctors/")

    def test_missing_portrait_fallback_renders_in_directory_and_detail(self):
        doctor = Doctor.objects.create(
            name="Fallback Doctor",
            slug="fallback-doctor",
        )

        directory_response = self.client.get(reverse("doctors"))
        detail_response = self.client.get(
            reverse("doctor_detail", kwargs={"slug": doctor.slug})
        )

        self.assertContains(directory_response, "Photo not supplied")
        self.assertContains(detail_response, "Photo not supplied")

    def test_uploaded_portrait_renders_and_admin_can_replace_it(self):
        doctor = Doctor.objects.create(
            name="Portrait Doctor",
            slug="portrait-doctor",
        )
        image_buffer = BytesIO()
        Image.new("RGB", (4, 5), color="white").save(image_buffer, format="JPEG")
        image_content = ContentFile(image_buffer.getvalue(), name="portrait.jpg")

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                doctor.image.save("doctor_jayshankar.jpg", image_content, save=True)
                directory_response = self.client.get(reverse("doctors"))
                self.assertContains(
                    directory_response,
                    "/media/doctors/doctor_jayshankar.jpg",
                )
                self.assertContains(
                    directory_response,
                    "Stock portrait of a medical professional",
                )
                self.assertEqual(
                    doctor.image.name,
                    "doctors/doctor_jayshankar.jpg",
                )
                detail_response = self.client.get(
                    reverse("doctor_detail", kwargs={"slug": doctor.slug})
                )
                self.assertContains(
                    detail_response,
                    "Stock portrait of a medical professional",
                )

                admin_user = ClinicUser.objects.create_superuser(
                    username="portrait-admin",
                    email="portrait-admin@example.test",
                    password="test-password",
                )
                self.client.force_login(admin_user)
                admin_response = self.client.get(
                    reverse("admin:doctors_doctor_change", args=[doctor.pk])
                )
                self.assertContains(admin_response, "Current portrait")
                self.assertContains(
                    admin_response,
                    "/media/doctors/doctor_jayshankar.jpg",
                )
                self.assertContains(admin_response, 'type="file"')

    def test_schedule_rejects_end_time_before_start_time(self):
        doctor = Doctor.objects.create(
            name="Clinic Doctor",
            slug="schedule-clinic-doctor",
        )
        schedule = DoctorSchedule(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(12, 0),
            end_time=time(11, 0),
        )

        with self.assertRaises(ValidationError):
            schedule.full_clean()

    def test_schedule_database_constraint_prevents_duplicate_start(self):
        doctor = Doctor.objects.create(
            name="Clinic Doctor",
            slug="duplicate-schedule-doctor",
        )
        DoctorSchedule.objects.create(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(7, 0),
            end_time=time(12, 0),
        )

        with self.assertRaises(IntegrityError):
            DoctorSchedule.objects.create(
                doctor=doctor,
                weekday=DoctorSchedule.Weekday.MONDAY,
                start_time=time(7, 0),
                end_time=time(13, 0),
            )

    def test_schedule_validation_rejects_overlapping_hours(self):
        doctor = Doctor.objects.create(
            name="Overlapping Clinic Doctor",
            slug="overlapping-clinic-doctor",
        )
        DoctorSchedule.objects.create(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.TUESDAY,
            start_time=time(7, 0),
            end_time=time(13, 0),
        )
        overlapping = DoctorSchedule(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.TUESDAY,
            start_time=time(12, 0),
            end_time=time(18, 0),
        )

        with self.assertRaises(ValidationError):
            overlapping.full_clean()

    @override_settings(APPOINTMENT_DEFAULT_SLOT_DURATION_MINUTES=30)
    def test_schedule_without_duration_uses_configured_default(self):
        doctor = Doctor.objects.create(
            name="Unconfigured Schedule Doctor",
            slug="unconfigured-schedule-doctor",
        )
        schedule = DoctorSchedule(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(7, 0),
            end_time=time(19, 0),
        )

        self.assertIsNone(schedule.slot_duration_minutes)
        self.assertEqual(schedule.effective_slot_duration_minutes, 30)
        schedule.full_clean()

    def test_schedule_cannot_exceed_clinic_operating_hours(self):
        doctor = Doctor.objects.create(
            name="Out of Hours Doctor",
            slug="out-of-hours-doctor",
        )
        schedule = DoctorSchedule(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(6, 30),
            end_time=time(19, 0),
        )

        with self.assertRaises(ValidationError):
            schedule.full_clean()

    def test_break_and_leave_validate_their_configured_time_ranges(self):
        doctor = Doctor.objects.create(
            name="Schedule Exception Doctor",
            slug="schedule-exception-doctor",
        )
        schedule = DoctorSchedule.objects.create(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(7, 0),
            end_time=time(19, 0),
            slot_duration_minutes=30,
        )
        invalid_break = DoctorScheduleBreak(
            schedule=schedule,
            start_time=time(6, 30),
            end_time=time(7, 0),
        )
        invalid_leave = DoctorAvailabilityException(
            doctor=doctor,
            date=timezone.localdate(),
            kind=DoctorAvailabilityException.Kind.LEAVE,
            start_time=time(6, 30),
            end_time=time(7, 0),
        )

        with self.assertRaises(ValidationError):
            invalid_break.full_clean()
        with self.assertRaises(ValidationError):
            invalid_leave.full_clean()

from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.utils import timezone
from django.urls import reverse

from accounts.models import PatientProfile
from dashboard.models import ClinicSettings, Notification
from doctors.models import (
    Doctor,
    DoctorAvailabilityException,
    DoctorSchedule,
    DoctorScheduleBreak,
)

from .models import Appointment
from .slots import available_slots_for


class AppointmentModelTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="appointment-patient",
            email="appointment-patient@example.com",
            password="A-long-test-password-938!",
        )
        self.patient = PatientProfile.objects.create(user=self.user)
        self.doctor = Doctor.objects.create(
            name="Appointment Clinic Doctor",
            slug="appointment-clinic-doctor",
        )
        self.weekday = (timezone.localdate().weekday() + 1) % 7
        self.appointment_date = timezone.localdate() + timedelta(days=1)
        self.schedule = DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=self.weekday,
            start_time=time(7, 0),
            end_time=time(19, 0),
            slot_duration_minutes=20,
        )

    def make_appointment(self, **overrides):
        values = {
            "patient": self.patient,
            "doctor": self.doctor,
            "schedule": self.schedule,
            "appointment_date": self.appointment_date,
            "start_time": time(7, 0),
        }
        values.update(overrides)
        return Appointment(**values)

    def test_duplicate_active_doctor_slot_is_rejected(self):
        self.make_appointment().save()

        with self.assertRaises(ValidationError):
            self.make_appointment().save()

    def test_database_unique_key_rejects_duplicate_reserved_slot(self):
        appointment = self.make_appointment()
        appointment.save()
        duplicate = self.make_appointment()
        duplicate.reserved_slot = appointment.reserved_slot

        with self.assertRaises(IntegrityError):
            Appointment.objects.bulk_create([duplicate])

    def test_cancelled_appointment_releases_its_unique_slot(self):
        appointment = self.make_appointment()
        appointment.save()
        appointment.status = Appointment.Status.CANCELLED
        appointment.save()

        replacement = self.make_appointment()
        replacement.save()

        self.assertIsNone(appointment.reserved_slot)
        self.assertIsNotNone(replacement.reserved_slot)

    def test_inactive_schedule_does_not_prevent_cancellation(self):
        appointment = self.make_appointment()
        appointment.save()
        self.schedule.is_active = False
        self.schedule.save(update_fields=["is_active"])

        appointment.transition_to(Appointment.Status.CANCELLED)

        self.assertEqual(appointment.status, Appointment.Status.CANCELLED)
        self.assertIsNone(appointment.reserved_slot)

    def test_rejected_appointment_releases_slot_and_reference_is_unique(self):
        appointment = self.make_appointment()
        appointment.save()
        reference = appointment.reference
        self.assertTrue(reference.startswith("JSHC-"))
        self.assertEqual(len(reference), 37)

        appointment.transition_to(Appointment.Status.REJECTED)

        self.assertIsNone(appointment.reserved_slot)
        replacement = self.make_appointment()
        replacement.save()
        self.assertNotEqual(reference, replacement.reference)

    def test_status_transitions_reject_invalid_or_premature_completion(self):
        appointment = self.make_appointment()
        appointment.save()

        appointment.transition_to(Appointment.Status.CONFIRMED)
        with self.assertRaises(ValidationError):
            appointment.transition_to(Appointment.Status.COMPLETED)
        with self.assertRaises(ValidationError):
            appointment.transition_to(Appointment.Status.PENDING)

    def test_appointment_rejects_time_outside_schedule(self):
        appointment = self.make_appointment(start_time=time(19, 0))

        with self.assertRaises(ValidationError):
            appointment.save()

    def test_appointment_rejects_overlap_with_existing_booking(self):
        first = self.make_appointment(start_time=time(9, 0))
        first.save()
        overlapping_schedule = DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=self.weekday,
            start_time=time(9, 10),
            end_time=time(10, 0),
            slot_duration_minutes=20,
        )
        overlapping = self.make_appointment(
            schedule=overlapping_schedule,
            start_time=time(9, 10),
        )

        with self.assertRaises(ValidationError):
            overlapping.save()

    def test_appointment_rejects_past_pending_date(self):
        appointment = self.make_appointment(
            appointment_date=timezone.localdate() - timedelta(days=1),
        )

        with self.assertRaises(ValidationError):
            appointment.save()


class AppointmentBookingViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="booking-patient",
            email="booking-patient@example.com",
            password="A-booking-test-password-781!",
        )
        self.patient = PatientProfile.objects.create(
            user=self.user,
            phone="+919876543210",
        )
        self.doctor = Doctor.objects.create(
            name="Bookable Clinic Doctor",
            slug="bookable-clinic-doctor",
        )
        self.appointment_date = timezone.localdate() + timedelta(days=1)
        self.schedule = DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=self.appointment_date.weekday(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            slot_duration_minutes=20,
        )
        self.client.force_login(self.user)

    def booking_data(self, **overrides):
        data = {
            "doctor": str(self.doctor.pk),
            "appointment_date": self.appointment_date.isoformat(),
            "start_time": "09:00",
            "reason": "General checkup",
        }
        data.update(overrides)
        return data

    def create_appointment(self, **overrides):
        values = {
            "patient": self.patient,
            "doctor": self.doctor,
            "schedule": self.schedule,
            "appointment_date": self.appointment_date,
            "start_time": time(9, 0),
            "reason": "General checkup",
        }
        values.update(overrides)
        appointment = Appointment(**values)
        appointment.save()
        return appointment

    def test_booking_requires_patient_login(self):
        self.client.logout()

        response = self.client.get(reverse("appointments:book"))

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('appointments:book')}",
        )

    def test_booking_page_uses_admin_configured_clinic_hours(self):
        ClinicSettings.objects.create(
            clinic_name="Configured Clinic",
            opening_time=time(9, 0),
            closing_time=time(17, 0),
        )

        response = self.client.get(reverse("appointments:book"))

        self.assertContains(response, "Clinic booking hours are 9 AM–5 PM")

    def test_available_slots_are_generated_from_active_schedule(self):
        response = self.client.get(
            reverse("appointments:available_slots"),
            {
                "doctor": self.doctor.pk,
                "date": self.appointment_date.isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [slot["value"] for slot in response.json()["slots"]],
            ["09:00", "09:20", "09:40"],
        )

    @override_settings(APPOINTMENT_DEFAULT_SLOT_DURATION_MINUTES=30)
    def test_default_duration_generates_slots_and_respects_breaks_and_leave(self):
        self.schedule.slot_duration_minutes = None
        self.schedule.save(update_fields=["slot_duration_minutes"])
        self.assertEqual(
            [
                slot.strftime("%H:%M")
                for slot in available_slots_for(
                    self.doctor,
                    self.appointment_date,
                )
            ],
            ["09:00", "09:30"],
        )

        self.schedule.slot_duration_minutes = 20
        self.schedule.save(update_fields=["slot_duration_minutes"])
        DoctorScheduleBreak.objects.create(
            schedule=self.schedule,
            start_time=time(9, 0),
            end_time=time(9, 20),
        )
        DoctorAvailabilityException.objects.create(
            doctor=self.doctor,
            date=self.appointment_date,
            kind=DoctorAvailabilityException.Kind.LEAVE,
            start_time=time(9, 40),
            end_time=time(10, 0),
        )

        self.assertEqual(
            [
                slot.strftime("%H:%M")
                for slot in available_slots_for(
                    self.doctor,
                    self.appointment_date,
                )
            ],
            ["09:20"],
        )

    @override_settings(APPOINTMENT_DEFAULT_SLOT_DURATION_MINUTES=15)
    def test_configured_default_duration_is_used_when_schedule_duration_is_blank(
        self,
    ):
        self.schedule.slot_duration_minutes = None
        self.schedule.save(update_fields=["slot_duration_minutes"])

        response = self.client.get(
            reverse("appointments:available_slots"),
            {
                "doctor": self.doctor.pk,
                "date": self.appointment_date.isoformat(),
            },
        )

        self.assertEqual(
            [slot["value"] for slot in response.json()["slots"]],
            ["09:00", "09:15", "09:30", "09:45"],
        )
        booking_response = self.client.post(
            reverse("appointments:book"),
            self.booking_data(start_time="09:15"),
        )
        self.assertEqual(booking_response.status_code, 302)

    @override_settings(APPOINTMENT_DEFAULT_SLOT_DURATION_MINUTES=30)
    def test_schedule_can_offer_default_duration_slots_from_seven_to_seven(self):
        self.schedule.start_time = time(7, 0)
        self.schedule.end_time = time(19, 0)
        self.schedule.slot_duration_minutes = None
        self.schedule.save()

        slots = available_slots_for(self.doctor, self.appointment_date)

        self.assertEqual(len(slots), 24)
        self.assertEqual(slots[0], time(7, 0))
        self.assertEqual(slots[-1], time(18, 30))

    def test_available_slots_explain_unavailable_and_fully_booked_dates(self):
        self.schedule.is_active = False
        self.schedule.save(update_fields=["is_active"])
        unavailable_response = self.client.get(
            reverse("appointments:available_slots"),
            {
                "doctor": self.doctor.pk,
                "date": self.appointment_date.isoformat(),
            },
        )
        self.assertEqual(
            unavailable_response.json()["message"],
            "No active doctor schedule is configured for the selected date.",
        )

        self.schedule.is_active = True
        self.schedule.save(update_fields=["is_active"])
        for slot in (time(9, 0), time(9, 20), time(9, 40)):
            self.create_appointment(start_time=slot)
        booked_response = self.client.get(
            reverse("appointments:available_slots"),
            {
                "doctor": self.doctor.pk,
                "date": self.appointment_date.isoformat(),
            },
        )
        self.assertEqual(booked_response.json()["slots"], [])
        self.assertIn("may be booked", booked_response.json()["message"])

    def test_available_slots_reject_invalid_requests_and_past_dates(self):
        invalid_response = self.client.get(
            reverse("appointments:available_slots"),
            {"doctor": "bad-id", "date": "invalid"},
        )
        past_response = self.client.get(
            reverse("appointments:available_slots"),
            {
                "doctor": self.doctor.pk,
                "date": (timezone.localdate() - timedelta(days=1)).isoformat(),
            },
        )

        self.assertEqual(invalid_response.status_code, 400)
        self.assertEqual(past_response.status_code, 200)
        self.assertEqual(past_response.json()["slots"], [])

    def test_available_slots_exclude_past_times_today(self):
        appointment_date = timezone.localdate()
        self.schedule.weekday = appointment_date.weekday()
        self.schedule.start_time = time(9, 0)
        self.schedule.end_time = time(10, 0)
        self.schedule.slot_duration_minutes = 30
        self.schedule.save()
        mocked_now = timezone.make_aware(
            datetime.combine(appointment_date, time(9, 29)),
            timezone.get_current_timezone(),
        )

        with patch("appointments.slots.timezone.localtime", return_value=mocked_now):
            slots = available_slots_for(self.doctor, appointment_date)

        self.assertEqual(slots, [time(9, 30)])

    def test_successful_booking_is_persisted_with_reference_and_pending_status(self):
        response = self.client.post(
            reverse("appointments:book"),
            self.booking_data(),
        )

        appointment = Appointment.objects.get()
        self.assertRedirects(
            response,
            reverse("appointments:detail", args=[appointment.pk]),
        )
        self.assertEqual(appointment.patient, self.patient)
        self.assertEqual(appointment.doctor, self.doctor)
        self.assertEqual(appointment.reason, "General checkup")
        self.assertEqual(appointment.status, Appointment.Status.PENDING)
        self.assertTrue(appointment.reference.startswith("JSHC-"))
        self.assertIsNotNone(appointment.created_at)
        self.assertIsNotNone(appointment.reserved_slot)

    def test_booking_preserves_the_doctors_fee_as_a_historical_snapshot(self):
        self.doctor.consultation_fee = 500
        self.doctor.save(update_fields=["consultation_fee"])

        response = self.client.post(
            reverse("appointments:book"),
            self.booking_data(),
        )

        self.assertEqual(response.status_code, 302)
        appointment = Appointment.objects.get()
        self.assertEqual(
            appointment.consultation_fee_at_booking,
            500,
        )
        self.doctor.consultation_fee = 700
        self.doctor.save(update_fields=["consultation_fee"])
        appointment.refresh_from_db()
        self.assertEqual(appointment.consultation_fee_at_booking, 500)

    def test_unavailable_or_duplicate_slot_is_not_saved(self):
        unavailable_response = self.client.post(
            reverse("appointments:book"),
            self.booking_data(start_time="10:00"),
        )
        self.assertEqual(unavailable_response.status_code, 400)
        self.assertEqual(Appointment.objects.count(), 0)

        first_response = self.client.post(
            reverse("appointments:book"),
            self.booking_data(),
        )
        self.assertEqual(first_response.status_code, 302)
        duplicate_response = self.client.post(
            reverse("appointments:book"),
            self.booking_data(),
        )

        self.assertEqual(duplicate_response.status_code, 400)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_past_date_booking_is_rejected_without_persistence(self):
        response = self.client.post(
            reverse("appointments:book"),
            self.booking_data(
                appointment_date=(timezone.localdate() - timedelta(days=1)).isoformat()
            ),
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Appointment.objects.count(), 0)

    def test_dashboard_detail_and_receipt_are_limited_to_own_appointments(self):
        appointment = self.create_appointment()

        history_response = self.client.get(reverse("appointments:history"))
        detail_response = self.client.get(
            reverse("appointments:detail", args=[appointment.pk])
        )
        receipt_response = self.client.get(
            reverse("appointments:receipt", args=[appointment.pk])
        )
        self.assertContains(history_response, appointment.reference)
        self.assertContains(detail_response, "General checkup")
        self.assertContains(receipt_response, "Print / save PDF")
        self.assertContains(receipt_response, appointment.reference)
        self.assertContains(receipt_response, "not proof of clinic confirmation")
        download_response = self.client.get(
            reverse("appointments:receipt_download", args=[appointment.pk])
        )
        self.assertEqual(download_response.status_code, 200)
        self.assertEqual(download_response["Content-Type"], "text/html; charset=utf-8")
        self.assertIn("attachment;", download_response["Content-Disposition"])
        self.assertIn(appointment.reference, download_response.content.decode())

        other_user = get_user_model().objects.create_user(
            username="other-patient",
            email="other-patient@example.com",
            password="A-other-patient-password-91!",
        )
        PatientProfile.objects.create(user=other_user)
        self.client.force_login(other_user)
        other_response = self.client.get(
            reverse("appointments:detail", args=[appointment.pk])
        )
        cancel_response = self.client.post(
            reverse("appointments:cancel", args=[appointment.pk])
        )
        other_download_response = self.client.get(
            reverse("appointments:receipt_download", args=[appointment.pk])
        )

        self.assertEqual(other_response.status_code, 404)
        self.assertEqual(cancel_response.status_code, 404)
        self.assertEqual(other_download_response.status_code, 404)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.PENDING)

    def test_history_search_status_and_date_filters_are_applied(self):
        pending = self.create_appointment()
        confirmed = self.create_appointment(
            start_time=time(9, 20),
            status=Appointment.Status.CONFIRMED,
        )

        response = self.client.get(
            reverse("appointments:history"),
            {
                "query": pending.reference[-8:],
                "status": Appointment.Status.PENDING,
                "from_date": self.appointment_date.isoformat(),
                "to_date": self.appointment_date.isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["appointments"].paginator.count, 1)
        self.assertContains(response, pending.reference)
        self.assertNotContains(response, confirmed.reference)

    def test_appointment_history_never_includes_another_patient(self):
        own_appointment = self.create_appointment()
        other_user = get_user_model().objects.create_user(
            username="history-other-patient",
            email="history-other-patient@example.com",
            password="A-history-other-password-52!",
        )
        other_patient = PatientProfile.objects.create(user=other_user)
        other_doctor = Doctor.objects.create(
            name="Other Patient Doctor",
            slug="other-patient-doctor",
        )
        other_schedule = DoctorSchedule.objects.create(
            doctor=other_doctor,
            weekday=self.appointment_date.weekday(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            slot_duration_minutes=20,
        )
        other_appointment = Appointment.objects.create(
            patient=other_patient,
            doctor=other_doctor,
            schedule=other_schedule,
            appointment_date=self.appointment_date,
            start_time=time(9, 0),
            reason="Private visit",
        )

        response = self.client.get(reverse("appointments:history"))

        self.assertContains(response, own_appointment.reference)
        self.assertNotContains(response, other_appointment.reference)
        self.assertNotContains(response, "Other Patient Doctor")

    def test_history_rejects_reversed_date_range_without_returning_unfiltered_rows(self):
        self.create_appointment()

        response = self.client.get(
            reverse("appointments:history"),
            {
                "from_date": (self.appointment_date + timedelta(days=1)).isoformat(),
                "to_date": self.appointment_date.isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["filter_form"].errors)
        self.assertEqual(response.context["appointments"].paginator.count, 0)

    def test_patient_cancellation_releases_slot_and_is_post_only(self):
        appointment = self.create_appointment()
        get_response = self.client.get(
            reverse("appointments:cancel", args=[appointment.pk])
        )
        post_response = self.client.post(
            reverse("appointments:cancel", args=[appointment.pk])
        )

        self.assertEqual(get_response.status_code, 405)
        self.assertRedirects(post_response, reverse("appointments:history"))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CANCELLED)
        self.assertIsNone(appointment.reserved_slot)
        self.assertIn(
            time(9, 0),
            available_slots_for(self.doctor, self.appointment_date),
        )

    def test_patient_cannot_cancel_a_completed_appointment(self):
        appointment = self.create_appointment(
            appointment_date=timezone.localdate() - timedelta(days=1),
            status=Appointment.Status.COMPLETED,
        )
        appointment.save()

        response = self.client.post(
            reverse("appointments:cancel", args=[appointment.pk])
        )

        self.assertRedirects(response, reverse("appointments:history"))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.COMPLETED)


class AppointmentAdminActionTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.patient_user = user_model.objects.create_user(
            username="admin-action-patient",
            email="admin-action-patient@example.com",
            password="A-patient-password-183!",
        )
        self.patient = PatientProfile.objects.create(user=self.patient_user)
        self.doctor = Doctor.objects.create(
            name="Admin Action Doctor",
            slug="admin-action-doctor",
        )
        appointment_date = timezone.localdate() + timedelta(days=1)
        self.schedule = DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=appointment_date.weekday(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            slot_duration_minutes=20,
        )
        self.appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            schedule=self.schedule,
            appointment_date=appointment_date,
            start_time=time(9, 0),
            reason="General checkup",
        )
        admin_user = user_model.objects.create_superuser(
            username="appointments-admin",
            email="appointments-admin@example.com",
            password="A-superuser-password-621!",
        )
        self.client.force_login(admin_user)
        self.changelist_url = reverse("admin:appointments_appointment_changelist")

    def post_action(self, action):
        return self.client.post(
            f"{self.changelist_url}?status__exact=pending",
            {
                "action": action,
                "_selected_action": [str(self.appointment.pk)],
                "index": "0",
            },
            follow=True,
        )

    def test_confirm_action_updates_selected_pending_appointment(self):
        response = self.post_action("confirm_appointments")

        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.CONFIRMED)
        self.assertContains(response, "1 appointment(s) updated to Confirmed.")
        notification = Notification.objects.get(user=self.patient.user)
        self.assertIn(self.appointment.reference, notification.message)

    def test_confirm_action_reports_inactive_schedule_without_server_error(self):
        self.schedule.is_active = False
        self.schedule.save(update_fields=["is_active"])

        response = self.post_action("confirm_appointments")

        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.PENDING)
        self.assertContains(response, "1 appointment(s) could not make that status transition.")

    def test_reject_action_releases_the_reserved_slot(self):
        response = self.post_action("reject_appointments")

        self.assertEqual(response.status_code, 200)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.REJECTED)
        self.assertIsNone(self.appointment.reserved_slot)

import csv
from datetime import time, timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import PatientProfile
from appointments.models import Appointment
from doctors.models import Doctor, DoctorSchedule

from .models import ClinicSettings, WebsiteContent


class ClinicSettingsTests(TestCase):
    def test_settings_is_a_singleton(self):
        settings = ClinicSettings.objects.create(
            clinic_name="Clinic",
        )

        self.assertEqual(settings.pk, 1)
        self.assertEqual(ClinicSettings.objects.count(), 1)

    def test_closing_time_must_follow_opening_time(self):
        settings = ClinicSettings(
            opening_time=time(19, 0),
            closing_time=time(7, 0),
        )

        with self.assertRaises(ValidationError):
            settings.full_clean()


class ClinicAdminDashboardTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="phase8-admin",
            email="phase8-admin@example.test",
            password="A-phase8-admin-password-824!",
        )
        self.dashboard_url = reverse("clinic_admin:home")
        self.client.force_login(self.admin)

    def make_staff(self, username):
        return get_user_model().objects.create_user(
            username=username,
            email=f"{username}@example.test",
            password="A-phase8-staff-password-824!",
            role=get_user_model().Role.STAFF,
            is_staff=True,
        )

    def add_permission(self, user, app_label, model, codename):
        permission = Permission.objects.get(
            content_type__app_label=app_label,
            content_type__model=model,
            codename=codename,
        )
        user.user_permissions.add(permission)

    def make_appointment_data(self):
        patient_user = get_user_model().objects.create_user(
            username="analytics-patient",
            email="analytics-patient@example.test",
            password="A-analytics-patient-password-824!",
            first_name="Private",
            last_name="Patient",
        )
        patient = PatientProfile.objects.create(
            user=patient_user,
            phone="+919876543210",
        )
        doctor = Doctor.objects.create(
            name="Analytics Clinic Doctor",
            slug="analytics-clinic-doctor",
        )
        tomorrow = timezone.localdate() + timedelta(days=1)
        schedule = DoctorSchedule.objects.create(
            doctor=doctor,
            weekday=tomorrow.weekday(),
            start_time=time(9, 0),
            end_time=time(11, 0),
            slot_duration_minutes=20,
        )
        appointments = [
            Appointment.objects.create(
                patient=patient,
                doctor=doctor,
                schedule=schedule,
                appointment_date=tomorrow,
                start_time=time(9, 0),
                status=Appointment.Status.PENDING,
            ),
            Appointment.objects.create(
                patient=patient,
                doctor=doctor,
                schedule=schedule,
                appointment_date=tomorrow,
                start_time=time(9, 20),
                status=Appointment.Status.CONFIRMED,
            ),
            Appointment.objects.create(
                patient=patient,
                doctor=doctor,
                schedule=schedule,
                appointment_date=timezone.localdate() - timedelta(days=1),
                start_time=time(9, 40),
                status=Appointment.Status.COMPLETED,
            ),
            Appointment.objects.create(
                patient=patient,
                doctor=doctor,
                schedule=schedule,
                appointment_date=timezone.localdate(),
                start_time=time(9, 0),
                status=Appointment.Status.CANCELLED,
            ),
        ]
        return patient, doctor, schedule, appointments

    def test_dashboard_requires_authenticated_authorized_staff_role(self):
        self.client.logout()
        anonymous_response = self.client.get(self.dashboard_url)
        self.assertRedirects(
            anonymous_response,
            f"{reverse('accounts:login')}?next={self.dashboard_url}",
        )

        patient = get_user_model().objects.create_user(
            username="phase8-patient",
            email="phase8-patient@example.test",
            password="A-phase8-patient-password-824!",
        )
        self.client.force_login(patient)
        patient_response = self.client.get(self.dashboard_url)
        self.assertEqual(patient_response.status_code, 403)

        staff = self.make_staff("phase8-unprivileged")
        self.client.force_login(staff)
        unprivileged_response = self.client.get(self.dashboard_url)
        self.assertEqual(unprivileged_response.status_code, 403)

        self.add_permission(
            staff,
            "dashboard",
            "websitecontent",
            "view_clinic_dashboard",
        )
        authorized_response = self.client.get(self.dashboard_url)
        self.assertEqual(authorized_response.status_code, 200)
        self.assertContains(authorized_response, "No analytics permissions assigned")

    def test_dashboard_calculates_appointment_analytics_from_database(self):
        self.make_appointment_data()

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["total_patients"], 1)
        self.assertEqual(response.context["stats"]["total_doctors"], 1)
        self.assertEqual(response.context["stats"]["total_appointments"], 4)
        self.assertEqual(response.context["stats"]["pending_appointments"], 1)
        self.assertEqual(response.context["stats"]["confirmed_appointments"], 1)
        self.assertEqual(response.context["stats"]["completed_appointments"], 1)
        self.assertEqual(response.context["stats"]["cancelled_appointments"], 1)
        self.assertEqual(response.context["stats"]["today_appointments"], 1)
        self.assertContains(response, "Analytics Clinic Doctor")
        self.assertContains(response, "Private Patient")
        self.assertContains(response, "Status distribution")

    def test_staff_without_patient_permission_does_not_see_patient_identity(self):
        self.make_appointment_data()
        staff = self.make_staff("appointment-viewer")
        self.add_permission(staff, "dashboard", "websitecontent", "view_clinic_dashboard")
        self.add_permission(staff, "appointments", "appointment", "view_appointment")
        self.client.force_login(staff)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Total appointments")
        self.assertNotContains(response, "Private Patient")
        self.assertNotIn("total_patients", response.context["stats"])
        self.assertNotContains(response, "Patients")

    def test_website_content_admin_supports_create_update_and_confirmed_delete(self):
        add_url = reverse("admin:dashboard_websitecontent_add")
        add_response = self.client.post(
            add_url,
            {
                "section": WebsiteContent.Section.HOME_HERO,
                "heading": "Admin-managed hero",
                "body": "An editable introduction.",
                "is_active": "on",
                "_save": "Save",
            },
        )

        self.assertEqual(add_response.status_code, 302)
        content = WebsiteContent.objects.get(section=WebsiteContent.Section.HOME_HERO)
        change_url = reverse("admin:dashboard_websitecontent_change", args=[content.pk])
        change_response = self.client.post(
            change_url,
            {
                "section": WebsiteContent.Section.HOME_HERO,
                "heading": "Updated admin heading",
                "body": "Updated content body.",
                "is_active": "on",
                "_save": "Save",
            },
        )
        self.assertEqual(change_response.status_code, 302)
        content.refresh_from_db()
        self.assertEqual(content.heading, "Updated admin heading")

        confirmation = self.client.get(
            reverse("admin:dashboard_websitecontent_delete", args=[content.pk])
        )
        self.assertEqual(confirmation.status_code, 200)
        self.assertContains(confirmation, "Are you sure")
        deleted = self.client.post(
            reverse("admin:dashboard_websitecontent_delete", args=[content.pk]),
            {"post": "yes"},
        )
        self.assertEqual(deleted.status_code, 302)
        self.assertFalse(WebsiteContent.objects.filter(pk=content.pk).exists())

    def test_dashboard_shows_recent_admin_audit_activity(self):
        self.client.post(
            reverse("admin:dashboard_websitecontent_add"),
            {
                "section": WebsiteContent.Section.HOME_HERO,
                "heading": "Audit test heading",
                "body": "Audit test body.",
                "is_active": "on",
                "_save": "Save",
            },
        )

        response = self.client.get(self.dashboard_url)

        self.assertContains(response, "Recent activity")
        self.assertContains(response, "phase8-admin")
        self.assertContains(response, "Added website content")

    def test_clinic_settings_admin_supports_create_and_update(self):
        add_url = reverse("admin:dashboard_clinicsettings_add")
        add_response = self.client.post(
            add_url,
            {
                "clinic_name": "Admin Clinic",
                "address": "Admin-entered address",
                "email": "admin-clinic@example.test",
                "primary_phone": "8797718911",
                "secondary_phone": "9709819838",
                "tertiary_phone": "",
                "opening_time": "08:00",
                "closing_time": "18:00",
                "_save": "Save",
            },
        )
        self.assertEqual(add_response.status_code, 302)
        settings = ClinicSettings.objects.get(pk=1)

        change_response = self.client.post(
            reverse("admin:dashboard_clinicsettings_change", args=[settings.pk]),
            {
                "clinic_name": "Updated Clinic",
                "address": "Updated address",
                "email": "updated-clinic@example.test",
                "primary_phone": "8797718911",
                "secondary_phone": "",
                "tertiary_phone": "",
                "opening_time": "09:00",
                "closing_time": "17:00",
                "_save": "Save",
            },
        )
        self.assertEqual(change_response.status_code, 302)
        settings.refresh_from_db()
        self.assertEqual(settings.clinic_name, "Updated Clinic")
        self.assertEqual(settings.opening_time, time(9, 0))

    def test_appointment_report_filters_and_exports_only_non_patient_fields(self):
        _, doctor, _, appointments = self.make_appointment_data()
        doctor.name = "=2+2"
        doctor.save(update_fields=["name"])
        staff = self.make_staff("report-viewer")
        self.add_permission(staff, "dashboard", "websitecontent", "view_clinic_dashboard")
        self.add_permission(staff, "appointments", "appointment", "view_appointment")
        self.client.force_login(staff)
        report_url = reverse("clinic_admin:reports")
        target = appointments[0]
        filters = {
            "from_date": target.appointment_date.isoformat(),
            "to_date": target.appointment_date.isoformat(),
            "status": Appointment.Status.PENDING,
        }

        preview = self.client.get(report_url, filters)
        response = self.client.get(report_url, {**filters, "export": "csv"})

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.context["result_count"], 1)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment;", response["Content-Disposition"])
        csv_content = b"".join(response.streaming_content).decode("utf-8")
        rows = list(csv.reader(StringIO(csv_content)))
        self.assertEqual(rows[0][0], "Booking reference")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][3], "'=2+2")
        self.assertNotIn("Private Patient", csv_content)
        self.assertNotIn("analytics-patient@example.test", csv_content)
        self.assertNotIn("+919876543210", csv_content)

    def test_reports_require_appointment_permission_and_reject_invalid_dates(self):
        staff = self.make_staff("report-limited")
        self.add_permission(staff, "dashboard", "websitecontent", "view_clinic_dashboard")
        self.client.force_login(staff)
        report_url = reverse("clinic_admin:reports")
        denied = self.client.get(report_url)
        self.assertEqual(denied.status_code, 403)

        self.client.force_login(self.admin)
        invalid = self.client.get(
            report_url,
            {
                "from_date": "2026-12-20",
                "to_date": "2026-12-01",
                "export": "csv",
            },
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertContains(invalid, "End date must be on or after start date.", status_code=400)

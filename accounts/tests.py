import re
from datetime import time, timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from appointments.models import Appointment
from dashboard.models import Notification
from doctors.models import Doctor, DoctorSchedule

from .models import PatientProfile

User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PatientAuthenticationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="patient-test",
            email="patient-test@example.com",
            password="A-long-test-password-938!",
        )
        self.profile = PatientProfile.objects.create(
            user=self.user,
            phone="+919876543210",
        )

    def registration_data(self, **overrides):
        data = {
            "username": "new-patient",
            "email": "new-patient@example.com",
            "first_name": "Asha",
            "last_name": "Patient",
            "phone": "+919876543210",
            "password1": "A-different-long-password-473!",
            "password2": "A-different-long-password-473!",
        }
        data.update(overrides)
        return data

    def register_and_get_activation_path(self, **overrides):
        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(**overrides),
        )
        self.assertRedirects(response, reverse("accounts:login"))
        match = re.search(r"https?://[^\s]+", mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return urlsplit(match.group(0)).path

    def test_registration_creates_inactive_patient_with_hashed_password(self):
        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(),
        )

        self.assertRedirects(response, reverse("accounts:login"))
        user = User.objects.get(username="new-patient")
        self.assertFalse(user.is_active)
        self.assertEqual(user.role, User.Role.PATIENT)
        self.assertNotEqual(user.password, "A-different-long-password-473!")
        self.assertTrue(user.check_password("A-different-long-password-473!"))
        self.assertEqual(user.patient_profile.phone, "+919876543210")
        self.assertEqual(len(mail.outbox), 1)

    def test_registration_rejects_bad_email_mobile_and_weak_password(self):
        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(
                email="not-an-email",
                phone="12345",
                password1="weak",
                password2="weak",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(username="new-patient").count(), 0)
        form = response.context["form"]
        self.assertTrue(form.errors["email"])
        self.assertTrue(form.errors["phone"])
        self.assertTrue(form.errors["password1"])

    def test_registration_rejects_password_mismatch(self):
        response = self.client.post(
            reverse("accounts:register"),
            self.registration_data(password2="not-the-same-password"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("password2", response.context["form"].errors)
        self.assertEqual(User.objects.filter(username="new-patient").count(), 0)

    def test_registration_prevents_duplicate_username_and_email(self):
        data = self.registration_data()
        self.client.post(reverse("accounts:register"), data)

        duplicate_email = self.client.post(
            reverse("accounts:register"),
            self.registration_data(username="another-patient"),
        )
        duplicate_username = self.client.post(
            reverse("accounts:register"),
            self.registration_data(email="another@example.com"),
        )

        self.assertEqual(duplicate_email.status_code, 200)
        self.assertEqual(duplicate_username.status_code, 200)
        self.assertEqual(User.objects.filter(email__iexact=data["email"]).count(), 1)
        self.assertEqual(User.objects.filter(username__iexact=data["username"]).count(), 1)

    def test_activation_link_activates_account_and_invalid_link_is_rejected(self):
        activation_path = self.register_and_get_activation_path()
        response = self.client.get(activation_path)

        self.assertRedirects(response, reverse("accounts:login"))
        self.assertTrue(User.objects.get(username="new-patient").is_active)

        invalid_response = self.client.get(
            reverse(
                "accounts:activate",
                args=["invalid-user", "invalid-token"],
            )
        )
        self.assertEqual(invalid_response.status_code, 400)
        self.assertTemplateUsed(invalid_response, "accounts/activation_invalid.html")

    def test_login_accepts_email_and_username_and_logout_requires_post(self):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.user.email.upper(),
                "password": "A-long-test-password-938!",
            },
        )

        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertIn("_auth_user_id", self.client.session)

        get_logout = self.client.get(reverse("accounts:logout"))
        self.assertEqual(get_logout.status_code, 405)
        logout = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(logout, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_patient_logout_rejects_missing_csrf_token(self):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        response = csrf_client.post(reverse("accounts:logout"))

        self.assertEqual(response.status_code, 403)
        self.assertIn("_auth_user_id", csrf_client.session)

    def test_invalid_or_inactive_login_is_rejected(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.user.username,
                "password": "incorrect-password",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())

        inactive_response = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.user.email,
                "password": "A-long-test-password-938!",
            },
        )
        self.assertEqual(inactive_response.status_code, 200)
        self.assertTrue(inactive_response.context["form"].non_field_errors())

    def test_non_patient_cannot_use_patient_login_or_profile(self):
        doctor = User.objects.create_user(
            username="doctor-login",
            email="doctor-login@example.com",
            password="A-doctor-test-password-873!",
            role=User.Role.DOCTOR,
            is_active=True,
        )

        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": doctor.username,
                "password": "A-doctor-test-password-873!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())

        self.client.force_login(doctor)
        profile_response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(profile_response.status_code, 403)

        password_change_response = self.client.get(
            reverse("accounts:password_change")
        )
        self.assertEqual(password_change_response.status_code, 403)

    def test_profile_requires_login_and_patient_cannot_access_admin(self):
        anonymous_response = self.client.get(reverse("accounts:profile"))
        self.assertRedirects(
            anonymous_response,
            f"{reverse('accounts:login')}?next={reverse('accounts:profile')}",
        )

        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.client.force_login(self.user)
        admin_response = self.client.get("/admin/")
        self.assertEqual(admin_response.status_code, 302)

    def test_authenticated_patient_can_edit_profile_and_upload_photo(self):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.client.force_login(self.user)

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                image_content = BytesIO()
                Image.new("RGB", (1, 1), color="green").save(
                    image_content,
                    format="PNG",
                )
                image = SimpleUploadedFile(
                    "profile.png",
                    image_content.getvalue(),
                    content_type="image/png",
                )
                response = self.client.post(
                    reverse("accounts:profile_edit"),
                    {
                        "first_name": "Updated",
                        "last_name": "Patient",
                        "phone": " +91 (98765) 43210 ",
                        "gender": PatientProfile.Gender.OTHER,
                        "address": "Example address",
                        "photo": image,
                    },
                )

                self.assertRedirects(response, reverse("accounts:profile"))
                self.profile.refresh_from_db()
                self.user.refresh_from_db()
                self.assertEqual(self.user.first_name, "Updated")
                self.assertEqual(self.profile.phone, "+919876543210")
                self.assertTrue(self.profile.photo.name.startswith("patients/profiles/"))

    def test_profile_edit_rejects_invalid_mobile_without_saving(self):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "first_name": "Changed",
                "last_name": "Patient",
                "phone": "not-a-mobile",
                "gender": PatientProfile.Gender.UNSPECIFIED,
                "address": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("phone", response.context["form"].errors)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.phone, "+919876543210")

    def test_password_reset_sends_email_and_changes_password(self):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("accounts:password_reset"),
            {"email": self.user.email},
        )

        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        reset_url = re.search(r"https?://[^\s]+", mail.outbox[0].body).group(0)
        reset_path = urlsplit(reset_url).path
        form_response = self.client.get(reset_path, follow=True)
        self.assertEqual(form_response.status_code, 200)
        self.assertTemplateUsed(
            form_response,
            "accounts/password_reset_confirm.html",
        )

        confirm_path = form_response.request["PATH_INFO"]
        confirm_response = self.client.post(
            confirm_path,
            {
                "new_password1": "A-new-secure-password-91!",
                "new_password2": "A-new-secure-password-91!",
            },
        )

        self.assertRedirects(
            confirm_response,
            reverse("accounts:password_reset_complete"),
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("A-new-secure-password-91!"))

    def test_password_reset_does_not_disclose_unknown_email(self):
        response = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "unknown@example.com"},
        )

        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_password_reset_does_not_send_for_inactive_patient(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("accounts:password_reset"),
            {"email": self.user.email},
        )

        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_password_reset_rejects_invalid_token(self):
        response = self.client.get(
            reverse(
                "accounts:password_reset_confirm",
                args=["invalid-user", "invalid-token"],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "accounts/password_reset_confirm.html",
        )
        self.assertNotContains(response, 'name="new_password1"')

    def test_password_change_requires_login_and_updates_authenticated_patient(self):
        anonymous_response = self.client.get(reverse("accounts:password_change"))
        self.assertEqual(anonymous_response.status_code, 302)

        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": "A-long-test-password-938!",
                "new_password1": "A-second-secure-password-91!",
                "new_password2": "A-second-secure-password-91!",
            },
        )

        self.assertRedirects(
            response,
            reverse("accounts:password_change_done"),
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("A-second-secure-password-91!"))


class PatientDashboardTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="dashboard-patient",
            email="dashboard-patient@example.com",
            password="A-dashboard-password-471!",
            first_name="Asha",
            is_active=True,
        )
        self.patient = PatientProfile.objects.create(
            user=self.user,
            phone="+919876543210",
        )
        self.doctor = Doctor.objects.create(
            name="Dashboard Clinic Doctor",
            slug="dashboard-clinic-doctor",
        )
        self.future_date = timezone.localdate() + timedelta(days=2)
        self.schedule = DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(11, 0),
            slot_duration_minutes=20,
        )
        self.client.force_login(self.user)

    def make_appointment(self, **overrides):
        values = {
            "patient": self.patient,
            "doctor": self.doctor,
            "schedule": self.schedule,
            "appointment_date": self.future_date,
            "start_time": time(9, 0),
            "reason": "General checkup",
        }
        values.update(overrides)
        return Appointment.objects.create(**values)

    def test_dashboard_summarizes_only_the_current_patient_records(self):
        self.make_appointment()
        self.make_appointment(
            start_time=time(9, 20),
            status=Appointment.Status.CONFIRMED,
        )
        self.make_appointment(
            appointment_date=timezone.localdate() - timedelta(days=1),
            start_time=time(9, 40),
            status=Appointment.Status.COMPLETED,
        )
        other_user = get_user_model().objects.create_user(
            username="dashboard-other",
            email="dashboard-other@example.com",
            password="A-dashboard-other-password-18!",
        )
        other_patient = PatientProfile.objects.create(user=other_user)
        other_doctor = Doctor.objects.create(
            name="Private Other Doctor",
            slug="private-other-doctor",
        )
        other_schedule = DoctorSchedule.objects.create(
            doctor=other_doctor,
            weekday=self.future_date.weekday(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            slot_duration_minutes=20,
        )
        Appointment.objects.create(
            patient=other_patient,
            doctor=other_doctor,
            schedule=other_schedule,
            appointment_date=self.future_date,
            start_time=time(9, 0),
            reason="Private appointment",
        )
        Notification.objects.create(
            user=self.user,
            category=Notification.Category.APPOINTMENT,
            title="Your appointment update",
            message="A status update.",
        )
        Notification.objects.create(
            user=other_user,
            title="Other patient's private notification",
            message="This must not appear.",
        )

        response = self.client.get(reverse("accounts:profile"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_appointments"], 3)
        self.assertEqual(response.context["upcoming_count"], 2)
        self.assertEqual(response.context["completed_count"], 1)
        self.assertEqual(response.context["pending_count"], 1)
        self.assertEqual(response.context["unread_notification_count"], 1)
        self.assertContains(response, "Your appointment update")
        self.assertNotContains(response, "Other patient&#x27;s private notification")
        self.assertNotContains(response, "Private Other Doctor")
        self.assertContains(response, "Book appointment")
        self.assertContains(response, "Recent activity")

    def test_dashboard_shows_database_backed_empty_states(self):
        response = self.client.get(reverse("accounts:profile"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_appointments"], 0)
        self.assertContains(response, "No upcoming appointments.")
        self.assertContains(response, "No notifications yet.")

    def test_dashboard_and_notifications_reject_non_patient_accounts(self):
        non_patient = get_user_model().objects.create_user(
            username="dashboard-doctor",
            email="dashboard-doctor@example.com",
            password="A-dashboard-doctor-password-45!",
            role=get_user_model().Role.DOCTOR,
        )
        self.client.force_login(non_patient)

        dashboard_response = self.client.get(reverse("accounts:profile"))
        notifications_response = self.client.get(
            reverse("accounts:notifications")
        )

        self.assertEqual(dashboard_response.status_code, 403)
        self.assertEqual(notifications_response.status_code, 403)

    def test_notification_list_is_private_and_mark_read_is_post_only(self):
        own_notification = Notification.objects.create(
            user=self.user,
            title="Private to this patient",
            message="Account update.",
        )
        other_user = get_user_model().objects.create_user(
            username="notification-other",
            email="notification-other@example.com",
            password="A-notification-other-password-18!",
        )
        other_notification = Notification.objects.create(
            user=other_user,
            title="Other patient's update",
            message="Private update.",
        )

        response = self.client.get(reverse("accounts:notifications"))
        get_mark_response = self.client.get(
            reverse("accounts:notification_read", args=[own_notification.pk])
        )

        self.assertContains(response, "Private to this patient")
        self.assertNotContains(response, "Other patient&#x27;s update")
        self.assertEqual(get_mark_response.status_code, 405)

        self.client.force_login(other_user)
        unauthorized_response = self.client.post(
            reverse("accounts:notification_read", args=[own_notification.pk])
        )
        self.assertEqual(unauthorized_response.status_code, 404)
        other_notification.refresh_from_db()
        self.assertFalse(other_notification.is_read)

    def test_patient_can_mark_own_notifications_read(self):
        notification = Notification.objects.create(
            user=self.user,
            title="Appointment status changed",
            message="An appointment update.",
        )
        second_notification = Notification.objects.create(
            user=self.user,
            title="Another appointment update",
            message="A second update.",
        )
        other_user = get_user_model().objects.create_user(
            username="mark-read-other",
            email="mark-read-other@example.com",
            password="A-mark-read-other-password-18!",
        )
        other_notification = Notification.objects.create(
            user=other_user,
            title="Other patient's unread notification",
            message="Must not be changed.",
        )

        response = self.client.post(
            reverse("accounts:notification_read", args=[notification.pk])
        )

        self.assertRedirects(response, reverse("accounts:notifications"))
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)

        all_read_response = self.client.post(
            reverse("accounts:notifications_read_all")
        )
        self.assertRedirects(all_read_response, reverse("accounts:notifications"))
        second_notification.refresh_from_db()
        other_notification.refresh_from_db()
        self.assertTrue(second_notification.is_read)
        self.assertFalse(other_notification.is_read)

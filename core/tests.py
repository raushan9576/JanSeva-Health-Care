from datetime import time
from decimal import Decimal
from io import BytesIO, StringIO
from html.parser import HTMLParser
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from dashboard.models import ClinicSettings, WebsiteContent
from doctors.models import Doctor, DoctorSchedule
from enquiries.forms import ClinicEnquiryForm
from enquiries.models import LabEnquiry, MedicineEnquiry
from services.models import Service


class FragmentLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.fragments = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if attributes.get("id"):
            self.ids.add(attributes["id"])
        if attributes.get("href"):
            fragment = urlsplit(attributes["href"]).fragment
            if fragment:
                self.fragments.add(fragment)


class HomePageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        doctor_names = [
            "Dr. Jayshankar PD Gupta",
            "Dr. Amitesh Chaudhary",
            "Major Dr. Yugun Prakash Singh",
            "Dr. Nidhi More",
            "Dr. Megha Saha",
        ]
        service_names = [
            "Diabetes Care",
            "Hair Fall",
            "Thyroid",
            "Kidney Stone",
            "Chest and Heart Diseases",
            "ENT Diseases",
            "Child Diseases",
            "Women's Health",
        ]
        for index, name in enumerate(doctor_names, start=1):
            Doctor.objects.create(
                name=name,
                slug=f"homepage-doctor-{index}",
            )
        for index, name in enumerate(service_names, start=1):
            Service.objects.create(
                name=name,
                slug=f"homepage-service-{index}",
                display_order=index,
            )

    def test_homepage_contains_sections_profiles_and_service_categories(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Jan Seva Health Care")
        self.assertContains(response, "जन सेवा हेल्थ केयर")
        self.assertContains(response, "7 AM – 7 PM")
        self.assertEqual(
            response.content.decode().count('class="doctor-card h-100"'), 5
        )
        self.assertEqual(
            response.content.decode().count('class="service-card h-100"'), 8
        )
        self.assertNotContains(
            response,
            reverse("service_detail", args=["homepage-service-1"]),
        )
        self.assertContains(response, reverse("doctors"))
        self.assertContains(response, reverse("services"))
        self.assertNotContains(response, "contact@example.test")
        self.assertNotContains(response, "Tiranga Chowk")
        for section in (
            "home",
            "about",
            "why-choose-us",
            "doctors",
            "services",
            "lab-services",
            "lab-enquiry",
            "medicine-enquiry",
            "appointment",
            "timings",
            "contact",
        ):
            with self.subTest(section=section):
                self.assertContains(response, f'id="{section}"')

    def test_internal_navigation_links_have_matching_sections(self):
        response = self.client.get(reverse("home"))
        parser = FragmentLinkParser()
        parser.feed(response.content.decode())

        self.assertTrue(parser.fragments)
        self.assertSetEqual(parser.fragments - parser.ids, set())

    def test_homepage_does_not_show_unconfirmed_contact_numbers(self):
        response = self.client.get(reverse("home"))

        for phone_number in ("8797718911", "9709819838", "9472144997"):
            with self.subTest(phone_number=phone_number):
                self.assertNotContains(response, phone_number)

    def test_homepage_uses_admin_managed_clinic_settings_and_website_content(self):
        ClinicSettings.objects.create(
            clinic_name="Configured Clinic",
            address="Admin-entered address",
            email="settings@example.test",
            primary_phone="+91 9876543210",
            secondary_phone="9709819838",
            opening_time=time(9, 0),
            closing_time=time(17, 30),
        )
        WebsiteContent.objects.create(
            section=WebsiteContent.Section.HOME_HERO,
            heading="A database-managed heading",
            body="A database-managed introduction.",
        )
        WebsiteContent.objects.create(
            section=WebsiteContent.Section.ABOUT_CLINIC,
            heading="A database-managed about heading",
            body="A database-managed about description.",
        )

        response = self.client.get(reverse("home"))

        self.assertNotContains(response, "A database-managed heading")
        self.assertNotContains(response, "A database-managed introduction.")
        self.assertContains(response, "A database-managed about heading")
        self.assertContains(response, "A database-managed about description.")
        self.assertContains(response, "Configured Clinic")
        self.assertContains(response, "Admin-entered address")
        self.assertContains(response, "settings@example.test")
        self.assertContains(response, "9 AM – 5:30 PM")
        self.assertContains(response, "9876543210")
        self.assertContains(response, "wa.me/919876543210")

    def test_enquiry_form_saves_a_valid_medicine_enquiry(self):
        response = self.client.post(
            reverse("submit_enquiry"),
            {
                "category": ClinicEnquiryForm.Category.MEDICINE,
                "name": "Sample Patient",
                "phone": "+91 9876543210",
                "details": "Availability enquiry only",
                "privacy_accepted": "on",
            },
        )

        self.assertRedirects(
            response,
            "/#medicine-enquiry",
            fetch_redirect_response=False,
        )
        self.assertEqual(MedicineEnquiry.objects.count(), 1)
        self.assertEqual(
            MedicineEnquiry.objects.get().name,
            "Sample Patient",
        )

    def test_invalid_enquiry_does_not_save_and_renders_field_errors(self):
        response = self.client.post(
            reverse("submit_enquiry"),
            {
                "category": ClinicEnquiryForm.Category.LAB,
                "name": "Sample Patient",
                "phone": "not-a-phone",
                "details": "Test availability question",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response, "Enter a valid phone number.", status_code=400
        )
        self.assertEqual(
            response.content.decode().count('class="doctor-card h-100"'),
            5,
        )
        self.assertEqual(
            response.content.decode().count('class="service-card h-100"'),
            8,
        )
        self.assertEqual(LabEnquiry.objects.count(), 0)


class ClinicDataSeedCommandTests(TestCase):
    def test_seed_creates_clinic_data_without_schedules_and_is_idempotent(self):
        call_command("seed_clinic_data", stdout=StringIO())
        call_command("seed_clinic_data", stdout=StringIO())

        self.assertEqual(Doctor.objects.count(), 5)
        self.assertEqual(Doctor.objects.count(), 5)
        self.assertEqual(
            set(Doctor.objects.values_list("name", flat=True)),
            {
                "Dr. Jayshankar PD. Gupta",
                "Dr. Amitesh Chaudhary",
                "Major Dr. Yugun Prakash Singh",
                "Dr. Nidhi More",
                "Dr. Megha Saha",
            },
        )
        self.assertEqual(
            set(Doctor.objects.values_list("consultation_fee", flat=True)),
            {Decimal("500.00")},
        )
        self.assertEqual(
            set(Service.objects.values_list("name", flat=True)),
            {
                "Diabetes Care",
                "Hair Fall",
                "Thyroid",
                "Kidney Stone",
                "Chest and Heart Diseases",
                "ENT Diseases",
                "Child Diseases",
                "Women's Health",
            },
        )
        self.assertEqual(Service.objects.filter(is_active=True).count(), 8)
        self.assertTrue(
            all(
                not service.description
                and service.estimated_fee is None
                and not service.doctors.exists()
                for service in Service.objects.all()
            )
        )
        self.assertEqual(DoctorSchedule.objects.count(), 0)
        settings_record = ClinicSettings.objects.get(pk=1)
        self.assertEqual(settings_record.opening_time, time(7, 0))
        self.assertEqual(settings_record.closing_time, time(19, 0))
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_seed_preserves_existing_service_category_edits(self):
        Service.objects.create(
            name="Diabetes Care",
            slug="clinic-edited-category",
            description="Clinic-managed description.",
            is_active=False,
            display_order=42,
        )

        call_command("seed_clinic_data", stdout=StringIO())

        service = Service.objects.get(name="Diabetes Care")
        self.assertEqual(service.slug, "clinic-edited-category")
        self.assertEqual(service.description, "Clinic-managed description.")
        self.assertFalse(service.is_active)
        self.assertEqual(service.display_order, 42)
        self.assertEqual(Service.objects.count(), 8)

    def test_seed_preserves_admin_edits_when_rerun(self):
        call_command("seed_clinic_data", stdout=StringIO())
        doctor = Doctor.objects.get(name="Dr. Jayshankar PD. Gupta")
        doctor.specialization = "Temporary value"
        doctor.slug = "admin-edited-doctor-slug"
        doctor.consultation_fee = Decimal("999.00")
        doctor.is_active = False
        doctor.save()

        call_command("seed_clinic_data", stdout=StringIO())

        doctor.refresh_from_db()
        self.assertEqual(doctor.specialization, "Temporary value")
        self.assertEqual(doctor.slug, "admin-edited-doctor-slug")
        self.assertEqual(doctor.consultation_fee, Decimal("999.00"))
        self.assertFalse(doctor.is_active)
        self.assertEqual(Doctor.objects.count(), 5)

    def test_seeded_doctor_profiles_are_rendered_with_the_original_logo(self):
        call_command("seed_clinic_data", stdout=StringIO())
        doctor = Doctor.objects.get(name="Dr. Amitesh Chaudhary")

        self.assertEqual(doctor.qualifications, "MBBS, MS (ENT)")
        self.assertEqual(doctor.designation, "ENT Specialist")
        self.assertEqual(
            doctor.procedures,
            "Micro Ear Surgery, Endoscopic Nasal and Ear Surgery\n"
            "Head Neck Surgery, Laser ENT Surgery\n"
            "Micro Laryngeal Surgery",
        )
        self.assertEqual(doctor.previous_hospital_experience, "Paras HMRI Patna")

        response = self.client.get(reverse("home"))

        self.assertContains(response, "Dr. Jayshankar PD. Gupta")
        self.assertContains(response, "Major Dr. Yugun Prakash Singh")
        self.assertContains(response, "MBBS, PG DMCH")
        self.assertContains(response, "7 years of experience")
        self.assertContains(response, "Consultation Fee: ₹500")
        self.assertContains(response, "/static/images/janseva-logo.jpeg")


class DoctorAndServiceCatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.doctor = Doctor.objects.create(
            name="Dr. Database Specialist",
            slug="database-specialist",
            qualifications="MBBS",
            specialization="Nephrology",
            experience_years=12,
            bio="Experienced in kidney care.",
            consultation_fee=Decimal("425.00"),
        )
        cls.other_doctor = Doctor.objects.create(
            name="Dr. Other Specialty",
            slug="other-specialty",
            specialization="Cardiology",
        )
        cls.inactive_doctor = Doctor.objects.create(
            name="Inactive Doctor",
            slug="inactive-doctor",
            is_active=False,
        )
        cls.schedule = DoctorSchedule.objects.create(
            doctor=cls.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(8, 0),
            end_time=time(12, 0),
        )
        cls.service = Service.objects.create(
            name="Kidney Care",
            slug="kidney-care",
            description="Support for kidney health.",
            estimated_fee=Decimal("250.00"),
        )
        cls.inactive_service = Service.objects.create(
            name="Inactive Service",
            slug="inactive-service",
            is_active=False,
        )
        cls.doctor.services.add(cls.service)

    def test_doctor_directory_searches_and_filters_database_profiles(self):
        response = self.client.get(
            reverse("doctors"),
            {"q": "Nephrology", "specialization": "Nephrology"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dr. Database Specialist")
        self.assertNotContains(response, "Dr. Other Specialty")
        self.assertNotContains(response, "Inactive Doctor")

    def test_doctor_profile_renders_qualification_fee_and_active_schedule(self):
        response = self.client.get(
            reverse("doctor_detail", args=[self.doctor.slug])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "MBBS")
        self.assertContains(response, "Nephrology")
        self.assertContains(response, "12 years")
        self.assertContains(response, "₹425")
        self.assertContains(response, "Appointment availability")
        self.assertContains(response, "Doctor-specific appointment times are not configured yet.")
        self.assertContains(response, "Kidney Care")
        self.assertNotContains(
            response,
            reverse("service_detail", args=[self.service.slug]),
        )

    def test_inactive_doctor_is_not_publicly_listed_or_accessible(self):
        response = self.client.get(reverse("doctors"))
        detail_response = self.client.get(
            reverse("doctor_detail", args=[self.inactive_doctor.slug])
        )

        self.assertNotContains(response, "Inactive Doctor")
        self.assertEqual(detail_response.status_code, 404)

    def test_service_directory_search_and_doctor_filter_use_database_relations(self):
        response = self.client.get(
            reverse("services"),
            {"q": "Kidney", "doctor": self.doctor.slug},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Kidney Care")
        self.assertNotContains(response, "Inactive Service")
        self.assertNotContains(
            response,
            reverse("service_detail", args=[self.service.slug]),
        )

    def test_service_detail_shows_description_fee_and_related_doctor(self):
        response = self.client.get(
            reverse("service_detail", args=[self.service.slug])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Support for kidney health.")
        self.assertContains(response, "₹250.00")
        self.assertContains(response, "Dr. Database Specialist")
        self.assertContains(
            response,
            reverse("doctor_detail", args=[self.doctor.slug]),
        )

    def test_inactive_service_is_not_publicly_listed_or_accessible(self):
        response = self.client.get(reverse("services"))
        detail_response = self.client.get(
            reverse("service_detail", args=[self.inactive_service.slug])
        )

        self.assertNotContains(response, "Inactive Service")
        self.assertEqual(detail_response.status_code, 404)


class CatalogAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = get_user_model().objects.create_superuser(
            username="catalog-admin",
            email="catalog-admin@example.com",
            password="A-secure-admin-password-817!",
        )

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_admin_can_open_doctor_service_and_schedule_management(self):
        doctor = Doctor.objects.create(
            name="Admin Managed Doctor",
            slug="admin-managed-doctor",
        )
        DoctorSchedule.objects.create(
            doctor=doctor,
            weekday=DoctorSchedule.Weekday.TUESDAY,
            start_time=time(9, 0),
            end_time=time(13, 0),
        )

        doctor_change = self.client.get(
            reverse("admin:doctors_doctor_change", args=[doctor.pk])
        )
        doctor_add = self.client.get(reverse("admin:doctors_doctor_add"))
        service_add = self.client.get(reverse("admin:services_service_add"))
        schedule_list = self.client.get(
            reverse("admin:doctors_doctorschedule_changelist")
        )

        self.assertEqual(doctor_change.status_code, 200)
        self.assertContains(doctor_change, "specialization")
        self.assertContains(doctor_change, "schedules-0-start_time")
        self.assertEqual(doctor_add.status_code, 200)
        self.assertContains(doctor_add, 'name="image"')
        self.assertEqual(service_add.status_code, 200)
        self.assertContains(service_add, 'name="image"')
        self.assertEqual(schedule_list.status_code, 200)

    def make_test_image(self, name):
        image_buffer = BytesIO()
        Image.new("RGB", (2, 2), color="green").save(image_buffer, format="PNG")
        return SimpleUploadedFile(
            name,
            image_buffer.getvalue(),
            content_type="image/png",
        )

    def inline_schedule_data(self, initial_forms, schedule=None):
        data = {
            "schedules-TOTAL_FORMS": "1",
            "schedules-INITIAL_FORMS": str(initial_forms),
            "schedules-MIN_NUM_FORMS": "0",
            "schedules-MAX_NUM_FORMS": "1000",
            "schedules-0-weekday": str(DoctorSchedule.Weekday.MONDAY),
            "schedules-0-start_time": "08:00",
            "schedules-0-end_time": "12:00",
            "schedules-0-slot_duration_minutes": "20",
            "schedules-0-is_active": "on",
        }
        if schedule is not None:
            data["schedules-0-id"] = str(schedule.pk)
        else:
            data["schedules-0-id"] = ""
        return data

    def test_admin_can_create_update_deactivate_and_delete_doctor(self):
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                doctor_add_data = {
                    "user": "",
                    "name": "Admin Added Doctor",
                    "slug": "",
                    "qualifications": "MBBS",
                    "specialization": "General Medicine",
                    "experience_years": "8",
                    "bio": "General medicine consultation.",
                    "phone": "",
                    "consultation_fee": "450.00",
                    "image": self.make_test_image("doctor.png"),
                    "is_active": "on",
                    **self.inline_schedule_data(initial_forms=0),
                    "_save": "Save",
                }
                add_response = self.client.post(
                    reverse("admin:doctors_doctor_add"),
                    doctor_add_data,
                )

                self.assertEqual(
                    add_response.status_code,
                    302,
                    add_response.context["adminform"].form.errors
                    if add_response.context
                    else add_response.content.decode(),
                )
                doctor = Doctor.objects.get(name="Admin Added Doctor")
                self.assertEqual(doctor.consultation_fee, Decimal("450.00"))
                self.assertEqual(doctor.specialization, "General Medicine")
                self.assertTrue(doctor.is_active)
                self.assertTrue(doctor.image.storage.exists(doctor.image.name))
                schedule = doctor.schedules.get()
                self.assertEqual(schedule.end_time, time(12, 0))

                doctor_change_data = {
                    "user": "",
                    "name": "Admin Updated Doctor",
                    "slug": doctor.slug,
                    "qualifications": "MBBS",
                    "specialization": "Neurology",
                    "experience_years": "9",
                    "bio": "Updated biography.",
                    "phone": "",
                    "consultation_fee": "525.00",
                    **self.inline_schedule_data(
                        initial_forms=1,
                        schedule=schedule,
                    ),
                    "schedules-0-end_time": "13:00",
                    "_save": "Save",
                }
                change_response = self.client.post(
                    reverse("admin:doctors_doctor_change", args=[doctor.pk]),
                    doctor_change_data,
                )

                self.assertEqual(
                    change_response.status_code,
                    302,
                    change_response.context["adminform"].form.errors
                    if change_response.context
                    else change_response.content.decode(),
                )
                doctor.refresh_from_db()
                self.assertEqual(doctor.name, "Admin Updated Doctor")
                self.assertEqual(doctor.consultation_fee, Decimal("525.00"))
                self.assertFalse(doctor.is_active)
                self.assertTrue(doctor.image.storage.exists(doctor.image.name))
                schedule.refresh_from_db()
                self.assertEqual(schedule.end_time, time(13, 0))

                delete_response = self.client.post(
                    reverse("admin:doctors_doctor_delete", args=[doctor.pk]),
                    {"post": "yes"},
                )
                self.assertEqual(delete_response.status_code, 302)
                self.assertFalse(Doctor.objects.filter(pk=doctor.pk).exists())
                self.assertFalse(
                    DoctorSchedule.objects.filter(pk=schedule.pk).exists()
                )

    def test_admin_can_create_and_deactivate_service_with_image(self):
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    reverse("admin:services_service_add"),
                    {
                        "name": "Admin Added Service",
                        "slug": "",
                        "description": "General service description.",
                        "estimated_fee": "250.00",
                        "image": self.make_test_image("service.png"),
                        "is_active": "on",
                        "display_order": "1",
                        "_save": "Save",
                    },
                )

                self.assertEqual(
                    response.status_code,
                    302,
                    response.context["adminform"].form.errors
                    if response.context
                    else response.content.decode(),
                )
                service = Service.objects.get(name="Admin Added Service")
                self.assertEqual(service.estimated_fee, Decimal("250.00"))
                self.assertTrue(service.is_active)
                self.assertTrue(service.image.storage.exists(service.image.name))

                change_response = self.client.post(
                    reverse("admin:services_service_change", args=[service.pk]),
                    {
                        "name": service.name,
                        "slug": service.slug,
                        "description": "Updated service description.",
                        "estimated_fee": "300.00",
                        "display_order": "2",
                        "_save": "Save",
                    },
                )
                self.assertEqual(change_response.status_code, 302)
                service.refresh_from_db()
                self.assertEqual(service.estimated_fee, Decimal("300.00"))
                self.assertFalse(service.is_active)

                delete_response = self.client.post(
                    reverse("admin:services_service_delete", args=[service.pk]),
                    {"post": "yes"},
                )
                self.assertEqual(delete_response.status_code, 302)
                self.assertFalse(Service.objects.filter(pk=service.pk).exists())

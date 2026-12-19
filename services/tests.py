from io import BytesIO
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from accounts.models import ClinicUser
from dashboard.models import ClinicSettings
from enquiries.models import LabEnquiry

from .lab_import import import_lab_workbook
from .models import LabPackage, LabTest, Service


class ServiceModelTests(TestCase):
    def test_service_keeps_fees_as_decimal_and_accepts_image_uploads(self):
        service = Service(
            name="Clinic service",
            slug="clinic-service",
            estimated_fee=Decimal("250.00"),
        )

        self.assertEqual(service.estimated_fee, Decimal("250.00"))
        self.assertEqual(service._meta.get_field("image").upload_to, "services/")

    def test_service_rejects_negative_fee(self):
        service = Service(
            name="Negative fee service",
            slug="negative-fee-service",
            estimated_fee=Decimal("-1.00"),
        )

        with self.assertRaises(ValidationError):
            service.full_clean()


class LabCatalogueTests(TestCase):
    headers = [
        "packageid",
        "packagename",
        "deptname",
        "TestCode",
        "TestName",
        "Rate",
        "Rate1",
        "SampleTypeName",
        "method",
        "ReportDeliverydays",
        "centre",
        "Testcentre",
        "OutSourceLab",
        "In_Out_House",
        "SampleRemarks",
        "TestCategory",
    ]

    def workbook(
        self,
        test_name="Glucose",
        child_price=110,
        test_price=120,
        sample_type="SERUM",
        method="Colorimetry",
    ):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "data"
        worksheet.append(self.headers)
        worksheet.append(
            [
                "100",
                "Glucose profile",
                "PACKAGE",
                "PK100",
                "Glucose profile",
                500,
                0,
                "",
                "",
                "",
                "SL SAHARSA",
                "",
                "",
                "",
                "",
                "A",
            ]
        )
        worksheet.append(
            [
                "100",
                "Glucose profile",
                "BIOCHEMISTRY",
                "T-1",
                test_name,
                child_price,
                0,
                sample_type,
                method,
                "2 working days",
                "SL SAHARSA",
                "SL SAHARSA",
                "",
                "InHouse",
                "Source sample note",
                "B",
            ]
        )
        worksheet.append(
            [
                "0",
                "",
                "BIOCHEMISTRY",
                " T-1 ",
                test_name,
                test_price,
                0,
                sample_type,
                method,
                "2 working days",
                "SL SAHARSA",
                "SL SAHARSA",
                "",
                "InHouse",
                "Source sample note",
                "B",
            ]
        )
        stream = BytesIO()
        workbook.save(stream)
        stream.seek(0)
        return stream

    def test_import_separates_packages_tests_and_is_idempotent(self):
        first = import_lab_workbook(self.workbook())

        self.assertEqual(first.source_rows, 3)
        self.assertEqual((first.imported, first.updated, first.skipped, first.failed), (2, 0, 0, 0))
        self.assertEqual((LabTest.objects.count(), LabPackage.objects.count()), (1, 1))

        test = LabTest.objects.get()
        package = LabPackage.objects.get()
        self.assertEqual(test.stable_code, "T-1")
        self.assertEqual(test.source_code, " T-1 ")
        self.assertEqual(test.source_rate, Decimal("120"))
        self.assertIsNone(test.price)
        self.assertFalse(test.is_verified)
        self.assertTrue(test.is_independently_bookable)
        self.assertEqual(test.source_centre, "SL SAHARSA")
        self.assertEqual(list(package.tests.all()), [test])
        self.assertEqual(package.source_rate, Decimal("500"))
        self.assertFalse(package.is_verified)

        second = import_lab_workbook(self.workbook())
        self.assertEqual((second.imported, second.updated, second.skipped, second.failed), (0, 0, 2, 0))
        self.assertEqual(LabTest.objects.count(), 1)
        self.assertEqual(LabPackage.objects.count(), 1)

    def test_changed_source_resets_verification_for_test_and_package(self):
        import_lab_workbook(self.workbook())
        test = LabTest.objects.get()
        test.is_verified = True
        test.is_available = True
        test.price = Decimal("90.00")
        test.save()
        package = LabPackage.objects.get()
        package.is_verified = True
        package.is_available = True
        package.price = Decimal("400.00")
        package.save()

        summary = import_lab_workbook(self.workbook(test_name="Updated glucose"))

        test.refresh_from_db()
        package.refresh_from_db()
        self.assertEqual(summary.updated, 2)
        self.assertFalse(test.is_verified)
        self.assertIsNone(test.price)
        self.assertFalse(test.is_available)
        self.assertFalse(package.is_verified)
        self.assertIsNone(package.price)

    def test_import_preserves_long_source_sample_and_method_values(self):
        sample_type = "S" * 587
        method = "M" * 276

        import_lab_workbook(
            self.workbook(sample_type=sample_type, method=method)
        )

        test = LabTest.objects.get()
        self.assertEqual(test.sample_type, sample_type)
        self.assertEqual(test.method, method)

    def test_import_preserves_admin_managed_package_members(self):
        import_lab_workbook(self.workbook())
        package = LabPackage.objects.get()
        manual_test = LabTest.objects.create(
            stable_code="MANUAL",
            source_code="MANUAL",
            name="Clinic-added package test",
        )
        package.tests.add(manual_test)

        import_lab_workbook(self.workbook())

        self.assertEqual(
            set(package.tests.values_list("stable_code", flat=True)),
            {"T-1", "MANUAL"},
        )

    def test_catalogue_hides_unverified_details_and_uses_clinic_whatsapp(self):
        import_lab_workbook(self.workbook())
        ClinicSettings.objects.create(primary_phone="+91 9876543210")

        response = self.client.get(reverse("services:lab_catalog"))

        self.assertContains(response, "Glucose")
        self.assertContains(response, "T-1")
        self.assertNotContains(response, "SERUM")
        self.assertNotContains(response, "Source sample note")
        self.assertNotContains(response, "₹120")
        self.assertContains(response, "https://wa.me/919876543210")

        test = LabTest.objects.get()
        response = self.client.get(
            reverse("services:lab_test_detail", args=[test.pk])
        )
        self.assertNotContains(response, "SERUM")
        self.assertNotContains(response, "Source sample note")

    def test_invalid_price_filter_is_reported_without_server_error(self):
        response = self.client.get(
            reverse("services:lab_catalog"),
            {"min_price": "NaN"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid minimum price.")

    def test_outsourced_filter_uses_verified_source_flag_and_centre(self):
        import_lab_workbook(self.workbook())
        test = LabTest.objects.get()
        test.in_out_house = "OutHouse"
        test.test_centre = "Central Reference Lab"
        test.is_verified = True
        test.save()

        response = self.client.get(
            reverse("services:lab_catalog"),
            {"mode": "outsourced"},
        )

        self.assertContains(response, "Outsourced")
        self.assertContains(response, "Central Reference Lab")

    def test_verified_test_details_are_published_and_filters_are_respected(self):
        import_lab_workbook(self.workbook())
        test = LabTest.objects.get()
        test.is_verified = True
        test.is_available = True
        test.price = Decimal("90.00")
        test.save()

        response = self.client.get(
            reverse("services:lab_catalog"),
            {"availability": "available", "min_price": "80", "max_price": "100"},
        )
        self.assertContains(response, "₹90.00")
        self.assertContains(response, "SERUM")
        self.assertContains(response, "2 working days")

        test.is_independently_bookable = False
        test.save()
        response = self.client.get(reverse("services:lab_catalog"))
        self.assertNotContains(response, "Test code")

    def test_lab_enquiry_is_stored_as_an_enquiry_not_a_booking(self):
        response = self.client.post(
            reverse("services:lab_enquiry"),
            {
                "name": "Patient Example",
                "phone": "+91 9876543210",
                "selected_item": "Glucose profile",
                "message": "Please share more information.",
                "privacy_accepted": "on",
            },
        )

        enquiry = LabEnquiry.objects.get()
        self.assertRedirects(response, reverse("services:lab_catalog") + "#enquiry")
        self.assertEqual(enquiry.selected_item, "Glucose profile")
        self.assertEqual(enquiry.status, LabEnquiry.Status.NEW)
        self.assertEqual(enquiry.details, "Please share more information.")

    def test_lab_catalogue_import_is_limited_to_authorized_admins(self):
        staff_user = ClinicUser.objects.create_user(
            username="lab-staff",
            email="lab-staff@example.test",
            password="test-password",
            role=ClinicUser.Role.STAFF,
            is_staff=True,
        )
        self.client.force_login(staff_user)
        response = self.client.get(reverse("admin:services_labtest_import"))
        self.assertEqual(response.status_code, 403)

        admin_user = ClinicUser.objects.create_superuser(
            username="lab-admin",
            email="lab-admin@example.test",
            password="test-password",
        )
        self.client.force_login(admin_user)
        response = self.client.get(reverse("admin:services_labtest_import"))
        self.assertEqual(response.status_code, 200)

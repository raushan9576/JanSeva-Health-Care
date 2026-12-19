from django.test import TestCase

from .models import LabEnquiry, MedicineEnquiry


class EnquiryModelTests(TestCase):
    def test_lab_and_medicine_enquiries_are_separate_models(self):
        lab = LabEnquiry.objects.create(
            name="Test enquiry",
            phone="+91 9876543210",
            details="General lab availability question",
            privacy_accepted=True,
        )
        medicine = MedicineEnquiry.objects.create(
            name="Test enquiry",
            phone="+91 9876543210",
            details="General medicine availability question",
            privacy_accepted=True,
        )

        self.assertEqual(LabEnquiry.objects.count(), 1)
        self.assertEqual(MedicineEnquiry.objects.count(), 1)
        self.assertIn("Lab enquiry", str(lab))
        self.assertIn("Medicine enquiry", str(medicine))

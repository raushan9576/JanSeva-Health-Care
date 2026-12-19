from django import forms
from django.db import models

from .models import LabEnquiry, MedicineEnquiry


class ClinicEnquiryForm(forms.Form):
    class Category(models.TextChoices):
        LAB = "lab", "Lab services"
        MEDICINE = "medicine", "Medicine enquiry"

    category = forms.ChoiceField(
        choices=Category.choices,
        widget=forms.HiddenInput(),
    )
    name = forms.CharField(
        max_length=120,
        label="Full name",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "name",
                "placeholder": "Your name",
            }
        ),
    )
    phone = forms.CharField(
        max_length=20,
        label="Phone number",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "tel",
                "placeholder": "Your phone number",
                "inputmode": "tel",
            }
        ),
    )
    details = forms.CharField(
        max_length=500,
        label="Enquiry details",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "maxlength": 500,
                "placeholder": "What would you like to enquire about?",
            }
        ),
    )
    privacy_accepted = forms.BooleanField(
        label=(
            "I agree to the clinic storing my name, phone and enquiry details "
            "to respond to my enquiry."
        ),
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Please enter your name.")
        return name

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not phone or not all(
            character.isdigit() or character in "+().- "
            for character in phone
        ):
            raise forms.ValidationError("Enter a valid phone number.")
        if sum(character.isdigit() for character in phone) < 7:
            raise forms.ValidationError("Enter at least seven digits.")
        return phone

    def clean_details(self):
        details = self.cleaned_data["details"].strip()
        if not details:
            raise forms.ValidationError("Please enter your enquiry.")
        return details

    def save(self):
        if not self.is_valid():
            raise ValueError("Cannot save an invalid enquiry form.")
        model = (
            LabEnquiry
            if self.cleaned_data["category"] == self.Category.LAB
            else MedicineEnquiry
        )
        return model.objects.create(
            name=self.cleaned_data["name"],
            phone=self.cleaned_data["phone"],
            details=self.cleaned_data["details"],
            privacy_accepted=self.cleaned_data["privacy_accepted"],
        )


class LabCatalogueEnquiryForm(forms.Form):
    name = forms.CharField(
        max_length=120,
        label="Patient name",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "name",
                "placeholder": "Your name",
            }
        ),
    )
    phone = forms.CharField(
        max_length=20,
        label="Phone number",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "tel",
                "placeholder": "Your phone number",
                "inputmode": "tel",
            }
        ),
    )
    selected_item = forms.CharField(
        max_length=255,
        required=False,
        label="Selected test or package",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
                "placeholder": "Select from the catalogue or enter a name",
            }
        ),
    )
    message = forms.CharField(
        max_length=500,
        label="Message",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 4,
                "maxlength": 500,
                "placeholder": "How can the clinic help?",
            }
        ),
    )
    privacy_accepted = forms.BooleanField(
        label="I agree that the clinic may store my enquiry details to respond.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Please enter your name.")
        return name

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not phone or not all(
            character.isdigit() or character in "+().- "
            for character in phone
        ):
            raise forms.ValidationError("Enter a valid phone number.")
        if sum(character.isdigit() for character in phone) < 7:
            raise forms.ValidationError("Enter at least seven digits.")
        return phone

    def clean_selected_item(self):
        return self.cleaned_data["selected_item"].strip()

    def clean_message(self):
        message = self.cleaned_data["message"].strip()
        if not message:
            raise forms.ValidationError("Please enter your enquiry.")
        return message

    def save(self):
        if not self.is_valid():
            raise ValueError("Cannot save an invalid lab enquiry form.")
        return LabEnquiry.objects.create(
            name=self.cleaned_data["name"],
            phone=self.cleaned_data["phone"],
            selected_item=self.cleaned_data["selected_item"],
            details=self.cleaned_data["message"],
            privacy_accepted=self.cleaned_data["privacy_accepted"],
        )

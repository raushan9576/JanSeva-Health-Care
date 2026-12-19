import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import ClinicUser, PatientProfile

MOBILE_NUMBER_PATTERN = re.compile(r"^\+?[1-9]\d{7,14}$")


def styled_fields(form):
    for field in form.fields.values():
        if isinstance(field.widget, forms.CheckboxInput):
            field.widget.attrs.setdefault("class", "form-check-input")
        elif not isinstance(field.widget, forms.HiddenInput):
            field.widget.attrs.setdefault("class", "form-control")


class PatientRegistrationForm(forms.ModelForm):
    phone = forms.CharField(
        max_length=20,
        label="Mobile number",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "tel",
                "inputmode": "tel",
                "placeholder": "+919876543210",
            }
        ),
    )
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "placeholder": "Create a password"}
        ),
    )
    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "Enter your password again",
            }
        ),
    )

    class Meta:
        model = ClinicUser
        fields = ["username", "email", "first_name", "last_name"]
        widgets = {
            "username": forms.TextInput(
                attrs={"autocomplete": "username", "placeholder": "Choose a username"}
            ),
            "email": forms.EmailInput(
                attrs={
                    "autocomplete": "email",
                    "placeholder": "you@example.com",
                }
            ),
            "first_name": forms.TextInput(
                attrs={"autocomplete": "given-name", "placeholder": "First name"}
            ),
            "last_name": forms.TextInput(
                attrs={"autocomplete": "family-name", "placeholder": "Last name"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        styled_fields(self)
        self.fields["username"].help_text = "Letters, numbers and @/./+/-/_ only."
        self.fields["email"].help_text = "Used for account activation and password reset."

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if ClinicUser.objects.filter(username__iexact=username).exclude(
            pk=self.instance.pk
        ).exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if ClinicUser.objects.filter(email__iexact=email).exclude(
            pk=self.instance.pk
        ).exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )
        return email

    def clean_phone(self):
        phone = re.sub(r"[\s().-]", "", self.cleaned_data["phone"])
        if not MOBILE_NUMBER_PATTERN.fullmatch(phone):
            raise forms.ValidationError(
                "Enter a valid mobile number with 8 to 15 digits, optionally prefixed by +."
            )
        return phone

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The passwords do not match.")
        if password1:
            candidate = ClinicUser(
                username=cleaned_data.get("username", ""),
                email=cleaned_data.get("email", ""),
                first_name=cleaned_data.get("first_name", ""),
                last_name=cleaned_data.get("last_name", ""),
            )
            try:
                validate_password(password1, user=candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.role = ClinicUser.Role.PATIENT
        user.is_active = False
        user.set_password(self.cleaned_data["password1"])
        if commit:
            with transaction.atomic():
                user.save()
                PatientProfile.objects.create(
                    user=user,
                    phone=self.cleaned_data["phone"],
                )
        return user


class PatientAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label="Email or username",
        widget=forms.TextInput(
            attrs={
                "autofocus": True,
                "autocomplete": "username",
                "placeholder": "Email or username",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        styled_fields(self)
        self.fields["password"].widget.attrs.update(
            {"autocomplete": "current-password", "placeholder": "Your password"}
        )

    def clean_username(self):
        identifier = self.cleaned_data["username"].strip()
        if "@" in identifier:
            user = get_user_model().objects.filter(email__iexact=identifier).first()
            if user:
                return user.get_username()
        return identifier

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.role != ClinicUser.Role.PATIENT:
            raise ValidationError(
                "This sign-in page is for patient accounts. Use your staff portal."
            )


class PatientPasswordResetForm(PasswordResetForm):
    def get_users(self, email):
        for user in super().get_users(email):
            if user.role == ClinicUser.Role.PATIENT:
                yield user


class PatientProfileForm(forms.ModelForm):
    first_name = forms.CharField(
        max_length=150,
        label="First name",
        widget=forms.TextInput(attrs={"autocomplete": "given-name"}),
    )
    last_name = forms.CharField(
        max_length=150,
        label="Last name",
        widget=forms.TextInput(attrs={"autocomplete": "family-name"}),
    )

    class Meta:
        model = PatientProfile
        fields = [
            "first_name",
            "last_name",
            "phone",
            "date_of_birth",
            "gender",
            "address",
            "photo",
        ]
        widgets = {
            "phone": forms.TextInput(
                attrs={"autocomplete": "tel", "inputmode": "tel"}
            ),
            "date_of_birth": forms.DateInput(
                attrs={"type": "date", "autocomplete": "bday"}
            ),
            "address": forms.Textarea(
                attrs={"rows": 3, "autocomplete": "street-address"}
            ),
            "photo": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png,image/webp"}
            ),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        styled_fields(self)
        self.fields["first_name"].initial = self.user.first_name
        self.fields["last_name"].initial = self.user.last_name
        self.fields["phone"].required = True

    def clean_phone(self):
        phone = re.sub(r"[\s().-]", "", self.cleaned_data["phone"])
        if not MOBILE_NUMBER_PATTERN.fullmatch(phone):
            raise forms.ValidationError(
                "Enter a valid mobile number with 8 to 15 digits, optionally prefixed by +."
            )
        return phone

    def save(self, commit=True):
        profile = super().save(commit=False)
        self.user.first_name = self.cleaned_data["first_name"].strip()
        self.user.last_name = self.cleaned_data["last_name"].strip()
        if commit:
            with transaction.atomic():
                self.user.save()
                profile.save()
        return profile

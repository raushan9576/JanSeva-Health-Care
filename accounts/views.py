
import logging
import smtplib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeDoneView,
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_str
from django.utils import timezone
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_http_methods, require_POST

from appointments.models import Appointment
from dashboard.models import Notification

from .decorators import patient_required
from .forms import (
    PatientAuthenticationForm,
    PatientPasswordResetForm,
    PatientProfileForm,
    PatientRegistrationForm,
)
from .models import ClinicUser, PatientProfile

logger = logging.getLogger(__name__)


def send_activation_email(request, user):
    uid = urlsafe_base64_encode(str(user.pk).encode("utf-8"))
    token = default_token_generator.make_token(user)

    activation_url = request.build_absolute_uri(
        reverse("accounts:activate", args=[uid, token])
    )

    message = render_to_string(
        "accounts/emails/activation.txt",
        {
            "user": user,
            "activation_url": activation_url,
            "clinic_name": "Jan Seva Health Care",
        },
    )

    sent_count = send_mail(
        subject="Activate your Jan Seva Health Care account",
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )

    if sent_count != 1:
        raise smtplib.SMTPException(
            "The activation email was not accepted."
        )


@require_http_methods(["GET", "POST"])
def register(request):

    if request.user.is_authenticated:
        if request.user.role == ClinicUser.Role.PATIENT:
            return redirect("accounts:profile")

        return redirect("home")

    form = PatientRegistrationForm(request.POST or None)

    if request.method == "POST" and form.is_valid():

        try:
            with transaction.atomic():
                user = form.save()
                send_activation_email(request, user)

        except (OSError, smtplib.SMTPException):
            logger.exception(
                "Patient account activation email delivery failed."
            )

            form.add_error(
                None,
                "We couldn't send the activation email. Please try again later.",
            )

            return render(
                request,
                "accounts/register.html",
                {"form": form},
                status=503,
            )

        messages.success(
            request,
            "Registration received. Check your email to activate your account.",
        )

        return redirect("accounts:login")

    return render(
        request,
        "accounts/register.html",
        {"form": form},
    )


def activate(request, uidb64, token):

    user_model = get_user_model()
    user = None

    try:
        user_id = force_str(
            urlsafe_base64_decode(uidb64)
        )

        user = user_model.objects.get(
            pk=user_id,
            role=ClinicUser.Role.PATIENT,
        )

    except (
        TypeError,
        ValueError,
        OverflowError,
        user_model.DoesNotExist,
    ):
        user = None

    if user is not None and default_token_generator.check_token(
        user, token
    ):

        if not user.is_active:
            user.is_active = True
            user.save(update_fields=["is_active"])

            messages.success(
                request,
                "Your account is active. You can now sign in.",
            )

        else:
            messages.info(
                request,
                "This account has already been activated.",
            )

        return redirect("accounts:login")

    return render(
        request,
        "accounts/activation_invalid.html",
        status=400,
    )


class PatientLoginView(LoginView):

    template_name = "accounts/login.html"
    authentication_form = PatientAuthenticationForm
    redirect_authenticated_user = True


class PatientLogoutView(LogoutView):

    next_page = reverse_lazy("accounts:login")


@patient_required
def profile(request):

    # Automatically create a missing patient profile.
    # Existing profiles are preserved.
    patient_profile, created = PatientProfile.objects.get_or_create(
        user=request.user
    )

    appointments = Appointment.objects.filter(
        patient=patient_profile
    )

    today = timezone.localdate()
    current_time = timezone.localtime().time()

    future_appointments = (
        Q(appointment_date__gt=today)
        | Q(
            appointment_date=today,
            start_time__gt=current_time,
        )
    )

    active_upcoming = appointments.filter(
        status__in=[
            Appointment.Status.PENDING,
            Appointment.Status.CONFIRMED,
        ]
    ).filter(future_appointments)

    notifications = Notification.objects.filter(
        user=request.user
    )

    return render(
        request,
        "accounts/profile.html",
        {
            "patient_profile": patient_profile,
            "total_appointments": appointments.count(),
            "upcoming_count": active_upcoming.count(),
            "completed_count": appointments.filter(
                status=Appointment.Status.COMPLETED
            ).count(),
            "pending_count": appointments.filter(
                status=Appointment.Status.PENDING
            ).count(),
            "upcoming_appointments": active_upcoming.select_related(
                "doctor",
                "service",
            ).order_by(
                "appointment_date",
                "start_time",
            )[:5],
            "recent_activity": appointments.select_related(
                "doctor"
            ).order_by(
                "-updated_at",
                "-created_at",
            )[:5],
            "recent_notifications": notifications[:4],
            "unread_notification_count": notifications.filter(
                is_read=False
            ).count(),
            "active_portal_nav": "dashboard",
        },
    )


@patient_required
def notifications(request):

    profile, created = PatientProfile.objects.get_or_create(
        user=request.user
    )

    user_notifications = Notification.objects.filter(
        user=request.user
    )

    page = Paginator(
        user_notifications,
        20,
    ).get_page(request.GET.get("page"))

    return render(
        request,
        "accounts/notifications.html",
        {
            "patient_profile": profile,
            "notifications": page,
            "unread_notification_count": user_notifications.filter(
                is_read=False
            ).count(),
            "active_portal_nav": "notifications",
        },
    )


@patient_required
@require_POST
def mark_notification_read(request, pk):

    notification = get_object_or_404(
        Notification,
        pk=pk,
        user=request.user,
    )

    if not notification.is_read:
        notification.is_read = True

        notification.save(
            update_fields=["is_read", "updated_at"]
        )

        messages.success(
            request,
            "Notification marked as read.",
        )

    return redirect("accounts:notifications")


@patient_required
@require_POST
def mark_all_notifications_read(request):

    updated_count = Notification.objects.filter(
        user=request.user,
        is_read=False,
    ).update(
        is_read=True,
        updated_at=timezone.now(),
    )

    if updated_count:
        messages.success(
            request,
            "All notifications marked as read.",
        )

    else:
        messages.info(
            request,
            "You have no unread notifications.",
        )

    return redirect("accounts:notifications")


@patient_required
@require_http_methods(["GET", "POST"])
def profile_edit(request):

    patient_profile, created = PatientProfile.objects.get_or_create(
        user=request.user
    )

    form = PatientProfileForm(
        request.POST or None,
        request.FILES or None,
        instance=patient_profile,
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():

        form.save()

        messages.success(
            request,
            "Your profile has been updated.",
        )

        return redirect("accounts:profile")

    return render(
        request,
        "accounts/profile_edit.html",
        {
            "form": form,
            "patient_profile": patient_profile,
        },
    )


class PatientPasswordResetView(PasswordResetView):

    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/emails/password_reset.txt"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    form_class = PatientPasswordResetForm
    success_url = reverse_lazy("accounts:password_reset_done")

    extra_email_context = {
        "site_name": "Jan Seva Health Care"
    }


class PatientPasswordResetDoneView(PasswordResetDoneView):

    template_name = "accounts/password_reset_done.html"


class PatientPasswordResetConfirmView(PasswordResetConfirmView):

    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


class PatientPasswordResetCompleteView(PasswordResetCompleteView):

    template_name = "accounts/password_reset_complete.html"


class PatientPasswordChangeView(PasswordChangeView):

    template_name = "accounts/password_change_form.html"
    success_url = reverse_lazy("accounts:password_change_done")

    def get_form(self, form_class=None):

        form = super().get_form(
            form_class or PasswordChangeForm
        )

        for field in form.fields.values():
            field.widget.attrs.setdefault(
                "class",
                "form-control",
            )

        return form


class PatientPasswordChangeDoneView(PasswordChangeDoneView):

    template_name = "accounts/password_change_done.html"

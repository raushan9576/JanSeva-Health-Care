from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.views import whatsapp_contact_number
from dashboard.models import ClinicSettings
from enquiries.forms import LabCatalogueEnquiryForm

from .models import LabDepartment, LabPackage, LabTest, Service


def _clinic_whatsapp_number():
    settings_record = ClinicSettings.objects.filter(pk=1).first()
    phones = []
    if settings_record:
        phones = [
            phone.strip()
            for phone in (
                settings_record.primary_phone,
                settings_record.secondary_phone,
                settings_record.tertiary_phone,
            )
            if phone.strip()
        ]
    return whatsapp_contact_number(phones)


def _price_filter(value, field_label, errors):
    value = value.strip()[:12]
    if not value:
        return None
    try:
        price = Decimal(value)
    except InvalidOperation:
        errors.append(f"Enter a valid {field_label} price.")
        return None
    if not price.is_finite():
        errors.append(f"Enter a valid {field_label} price.")
        return None
    if price < 0:
        errors.append(f"{field_label.capitalize()} price cannot be negative.")
        return None
    return price


def _pagination_query(request, key, page_number):
    query = request.GET.copy()
    query[key] = page_number
    return query.urlencode()


def lab_catalog(request, enquiry_form=None, status=200):
    search_query = request.GET.get("q", "").strip()[:100]
    selected_department = request.GET.get("department", "").strip()[:12]
    selected_availability = request.GET.get("availability", "").strip()
    selected_mode = request.GET.get("mode", "").strip()
    filter_errors = []
    min_price = _price_filter(
        request.GET.get("min_price", ""),
        "minimum",
        filter_errors,
    )
    max_price = _price_filter(
        request.GET.get("max_price", ""),
        "maximum",
        filter_errors,
    )
    if min_price is not None and max_price is not None and min_price > max_price:
        filter_errors.append("Minimum price cannot exceed maximum price.")
        min_price = max_price = None

    tests = LabTest.objects.filter(
        is_active=True,
        is_independently_bookable=True,
    ).select_related("department").defer("source_rows")
    package_test_fields = LabTest.objects.filter(is_active=True).only(
        "id",
        "stable_code",
        "source_code",
        "name",
        "is_active",
    )
    packages = (
        LabPackage.objects.filter(is_active=True)
        .defer("source_rows", "source_test_codes")
        .prefetch_related(Prefetch("tests", queryset=package_test_fields))
    )
    if search_query:
        tests = tests.filter(
            Q(name__icontains=search_query)
            | Q(source_code__icontains=search_query)
            | Q(stable_code__icontains=search_query)
        )
        packages = packages.filter(
            Q(name__icontains=search_query)
            | Q(source_code__icontains=search_query)
            | Q(source_package_id__icontains=search_query)
            | Q(tests__name__icontains=search_query)
            | Q(tests__source_code__icontains=search_query)
        ).distinct()
    if selected_department:
        if selected_department.isdigit():
            tests = tests.filter(department_id=selected_department)
        else:
            filter_errors.append("Choose a valid department.")
            selected_department = ""
    if selected_availability in {"available", "unavailable"}:
        tests = tests.filter(
            is_verified=True,
            is_available=selected_availability == "available",
        )
        packages = packages.filter(
            is_verified=True,
            is_available=selected_availability == "available",
        )
    elif selected_availability:
        filter_errors.append("Choose a valid availability filter.")
        selected_availability = ""
    if selected_mode == "in_house":
        tests = tests.filter(is_verified=True, in_out_house__iexact="InHouse")
    elif selected_mode == "outsourced":
        tests = tests.filter(is_verified=True, in_out_house__iexact="OutHouse")
    elif selected_mode:
        filter_errors.append("Choose a valid laboratory type.")
        selected_mode = ""
    if min_price is not None or max_price is not None:
        tests = tests.filter(is_verified=True, price__isnull=False)
        packages = packages.filter(is_verified=True, price__isnull=False)
        if min_price is not None:
            tests = tests.filter(price__gte=min_price)
            packages = packages.filter(price__gte=min_price)
        if max_price is not None:
            tests = tests.filter(price__lte=max_price)
            packages = packages.filter(price__lte=max_price)

    test_page = Paginator(tests, 12).get_page(request.GET.get("test_page"))
    package_page = Paginator(packages, 6).get_page(request.GET.get("package_page"))
    departments = LabDepartment.objects.filter(
        is_active=True,
        tests__is_active=True,
    ).distinct()
    if enquiry_form is None:
        enquiry_form = LabCatalogueEnquiryForm(
            initial={"selected_item": request.GET.get("selected_item", "")[:255]}
        )

    return render(
        request,
        "services/lab_catalog.html",
        {
            "tests": test_page,
            "packages": package_page,
            "departments": departments,
            "search_query": search_query,
            "selected_department": selected_department,
            "selected_availability": selected_availability,
            "selected_mode": selected_mode,
            "min_price": request.GET.get("min_price", "")[:12],
            "max_price": request.GET.get("max_price", "")[:12],
            "filter_errors": filter_errors,
            "test_previous_query": _pagination_query(
                request, "test_page", test_page.previous_page_number()
            )
            if test_page.has_previous()
            else "",
            "test_next_query": _pagination_query(
                request, "test_page", test_page.next_page_number()
            )
            if test_page.has_next()
            else "",
            "package_previous_query": _pagination_query(
                request, "package_page", package_page.previous_page_number()
            )
            if package_page.has_previous()
            else "",
            "package_next_query": _pagination_query(
                request, "package_page", package_page.next_page_number()
            )
            if package_page.has_next()
            else "",
            "enquiry_form": enquiry_form,
            "whatsapp_number": _clinic_whatsapp_number(),
        },
        status=status,
    )


def lab_test_detail(request, pk):
    test = get_object_or_404(
        LabTest.objects.select_related("department").defer("source_rows"),
        pk=pk,
        is_active=True,
        is_independently_bookable=True,
    )
    return render(
        request,
        "services/lab_test_detail.html",
        {
            "test": test,
            "whatsapp_number": _clinic_whatsapp_number(),
        },
    )


def lab_package_detail(request, pk):
    package = get_object_or_404(
        LabPackage.objects.defer("source_rows", "source_test_codes").prefetch_related(
            Prefetch(
                "tests",
                queryset=LabTest.objects.filter(is_active=True).only(
                    "id",
                    "stable_code",
                    "source_code",
                    "name",
                    "is_active",
                ),
            )
        ),
        pk=pk,
        is_active=True,
    )
    return render(
        request,
        "services/lab_package_detail.html",
        {
            "package": package,
            "whatsapp_number": _clinic_whatsapp_number(),
        },
    )


def lab_enquiry(request):
    if request.method != "POST":
        return redirect("services:lab_catalog")

    form = LabCatalogueEnquiryForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(
            request,
            "Your laboratory enquiry was received. This is not a test booking confirmation.",
        )
        return redirect(f"{reverse('services:lab_catalog')}#enquiry")

    messages.error(request, "Please review the form and correct the errors.")
    return lab_catalog(request, enquiry_form=form, status=400)


def service_detail(request, slug):
    service = get_object_or_404(Service, slug=slug, is_active=True)
    return render(request, "services/detail.html", {"service": service})

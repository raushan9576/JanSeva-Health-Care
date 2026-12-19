from django.urls import path

from . import views

app_name = "services"

urlpatterns = [
    path("", views.lab_catalog, name="lab_catalog"),
    path("enquiry/", views.lab_enquiry, name="lab_enquiry"),
    path("tests/<int:pk>/", views.lab_test_detail, name="lab_test_detail"),
    path("packages/<int:pk>/", views.lab_package_detail, name="lab_package_detail"),
]

from django.urls import path

from . import views

app_name = "clinic_admin"

urlpatterns = [
    path("", views.dashboard_home, name="home"),
    path("reports/appointments/", views.appointment_reports, name="reports"),
]

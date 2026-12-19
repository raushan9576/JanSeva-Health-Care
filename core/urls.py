from django.urls import path

from . import views


urlpatterns = [
    path("", views.home, name="home"),
    path("enquiries/submit/", views.submit_enquiry, name="submit_enquiry"),
    path("doctors/", views.doctor_list, name="doctors"),
    path("doctors/<slug:slug>/", views.doctor_detail, name="doctor_detail"),
    path("services/", views.service_list, name="services"),
    path("services/<slug:slug>/", views.service_detail, name="service_detail"),
]

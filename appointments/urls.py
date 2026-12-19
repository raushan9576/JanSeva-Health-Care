from django.urls import path

from . import views

app_name = "appointments"

urlpatterns = [
    path("", views.history, name="history"),
    path("book/", views.book, name="book"),
    path("available-slots/", views.available_slots, name="available_slots"),
    path("<int:pk>/receipt/download/", views.receipt_download, name="receipt_download"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/receipt/", views.receipt, name="receipt"),
    path("<int:pk>/cancel/", views.cancel, name="cancel"),
]

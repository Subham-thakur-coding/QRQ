
from django.urls import path

from . import views

app_name = "customers"

urlpatterns = [
    path("profile/", views.customer_profile, name="profile"),
]

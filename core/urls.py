from django.urls import path
from . import views

app_name = "core"

urlpatterns = [
    path(
        "dashboard/",
        views.dashboard,
        name="dashboard",
    ),

    path(
        "owner/accounts/",
        views.owner_account_management,
        name="owner_account_management",
    ),

    path(
        "business/profile/",
        views.business_profile,
        name="business_profile",
    ),
]
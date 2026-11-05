from django.urls import path

from . import views

app_name = "escalations"

urlpatterns = [
    # Customer
    path("raise/", views.create_escalation, name="create"),
    path("my-escalations/", views.customer_escalations, name="customer_list"),
    path(
        "my-escalations/<str:tracking_id>/",
        views.customer_escalation_detail,
        name="customer_detail",
    ),

    # Staff
    path("staff/", views.staff_escalations, name="staff_list"),
    path(
        "staff/<str:tracking_id>/",
        views.staff_escalation_detail,
        name="staff_detail",
    ),
    path(
        "staff/<str:tracking_id>/claim/",
        views.claim_escalation,
        name="claim",
    ),
    path(
        "staff/<str:tracking_id>/update/",
        views.update_escalation,
        name="update",
    ),

    # Admin / Owner Management
    path(
        "management/",
        views.management_escalations,
        name="management_list",
    ),
    path(
        "management/<str:tracking_id>/",
        views.management_escalation_detail,
        name="management_detail",
    ),

    path(
        "management/<str:tracking_id>/update/",
        views.manage_escalation,
        name="management_update",
    ),

]
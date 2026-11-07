from django.urls import path
from queues import views

app_name = "queues"

urlpatterns = [
    path(
        "staff/queue/",
        views.staff_queue,
        name="staff_queue",
    ),
    path(
        "staff/queue/snapshot/",
        views.staff_queue_snapshot,
        name="staff_queue_snapshot",
    ),
    path(
        "queue/display/<slug:business_slug>/<int:department_id>/",
        views.tv_display,
        name="tv_display",
    ),
    path(
        "queue/display/<slug:business_slug>/<int:department_id>/snapshot/",
        views.tv_snapshot,
        name="tv_snapshot",
    ),
    path(
        "queue/display/<slug:business_slug>/all/",
        views.tv_hospital_display,
        name="tv_hospital_display",
    ),
    path(
        "queue/display/<slug:business_slug>/all/snapshot/",
        views.tv_hospital_snapshot,
        name="tv_hospital_snapshot",
    ),
]
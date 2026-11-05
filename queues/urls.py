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
        "queue/display/<slug:business_slug>/<int:department_id>/",
        views.tv_display,
        name="tv_display",
    ),
]
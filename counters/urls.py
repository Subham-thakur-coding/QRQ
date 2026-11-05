from django.urls import path

from . import views


app_name = "counters"

urlpatterns = [
    path("", views.counter_list, name="counter_list"),
    path("create/", views.counter_create, name="counter_create"),
    path("<int:counter_id>/edit/", views.counter_edit, name="counter_edit"),
    path(
        "<int:counter_id>/toggle-status/",
        views.counter_toggle_status,
        name="counter_toggle_status",
    ),
]

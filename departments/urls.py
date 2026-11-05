from django.urls import path

from departments import views


app_name = "departments"


urlpatterns = [
    # Department Management
    path(
        "",
        views.department_list,
        name="department_list",
    ),
    path(
        "create/",
        views.department_create,
        name="department_create",
    ),
    path(
        "<int:department_id>/edit/",
        views.department_edit,
        name="department_edit",
    ),
    path(
        "<int:department_id>/toggle-status/",
        views.department_toggle_status,
        name="department_toggle_status",
    ),

    # Service Management
    path(
        "<int:department_id>/services/create/",
        views.service_create,
        name="service_create",
    ),
    path(
        "<int:department_id>/services/<int:service_id>/edit/",
        views.service_edit,
        name="service_edit",
    ),
    path(
        "<int:department_id>/services/<int:service_id>/toggle-status/",
        views.service_toggle_status,
        name="service_toggle_status",
    ),
]

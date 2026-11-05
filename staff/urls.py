
from django.urls import path

from staff import views


app_name = "staff"

urlpatterns = [
    # Staff attendance
    path(
        "attendance/",
        views.attendance,
        name="attendance",
    ),
    path(
        "attendance/check-in/",
        views.check_in,
        name="check_in",
    ),
    path(
        "attendance/check-out/",
        views.check_out,
        name="check_out",
    ),

    # Admin / Owner attendance management
    path(
        "attendance/management/",
        views.attendance_management,
        name="attendance_management",
    ),
    path(
        "attendance/management/add/",
        views.attendance_correction,
        name="attendance_correction",
    ),
    path(
        "attendance/management/<int:attendance_id>/edit/",
        views.attendance_correction,
        name="attendance_correction_edit",
    ),

    # Staff leave
    path(
        "leave/",
        views.leave_list,
        name="leave_list",
    ),
    path(
        "leave/create/",
        views.leave_create,
        name="leave_create",
    ),
]

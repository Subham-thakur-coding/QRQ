
from django.urls import path

from hr import views


app_name = "hr"


urlpatterns = [
    # Employee Management
    path(
        "employees/",
        views.employee_list,
        name="employee_list",
    ),
    path(
        "employees/create/",
        views.employee_create,
        name="employee_create",
    ),
    path(
        "employees/<str:employee_id>/toggle-status/",
        views.employee_toggle_status,
        name="employee_toggle_status",
    ),

    # Leave Management
    path(
        "leave/",
        views.leave_management,
        name="leave_management",
    ),
    path(
        "leave/<int:leave_id>/review/",
        views.leave_review,
        name="leave_review",
    ),

    # Salary Management
    path(
        "salary/",
        views.salary_management,
        name="salary_management",
    ),
    path(
        "salary/create/",
        views.salary_structure_create,
        name="salary_structure_create",
    ),
    path(
        "salary/<int:salary_id>/edit/",
        views.salary_structure_edit,
        name="salary_structure_edit",
    ),

    # Business Working Days
    path(
        "working-days/",
        views.working_days_settings,
        name="working_days_settings",
    ),

    # Payroll Management
    path(
        "payroll/",
        views.payroll_management,
        name="payroll_management",
    ),
    path(
        "payroll/generate/",
        views.payroll_generate,
        name="payroll_generate",
    ),
    path(
        "payroll/<int:payroll_id>/update-status/",
        views.payroll_update_status,
        name="payroll_update_status",
    ),

    # Staff Personal Payroll History
    path(
        "my-payroll/",
        views.employee_payroll_history,
        name="employee_payroll_history",
    ),

    path(
        "payroll/recalculate/",
        views.payroll_recalculate,
        name="payroll_recalculate",
    ),

]

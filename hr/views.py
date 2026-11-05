
import uuid

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.core.exceptions import ValidationError, PermissionDenied

from hr.services import (
    generate_monthly_payroll,
    recalculate_draft_payroll,
)
from accounts.decorators import role_required
from core.models import BusinessMembership
from staff.models import LeaveRequest, StaffProfile
from hr.forms import (
    EmployeeCreateForm,
    SalaryStructureForm,
    WorkingDaysForm,
    PayrollGenerationForm,
)
from hr.models import SalaryStructure, PayrollRecord


User = get_user_model()


# =========================================================
# EMPLOYEE UTILITIES
# =========================================================

def generate_employee_id():
    """
    Generate a unique employee ID.

    Example: EMP-A12B34CD
    """

    while True:
        employee_id = f"EMP-{uuid.uuid4().hex[:8].upper()}"

        if not StaffProfile.objects.filter(
            employee_id=employee_id
        ).exists():
            return employee_id


def get_management_business(request):
    """
    Return a business the logged-in ADMIN or OWNER
    is authorized to manage.
    """

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    requested_id = (
        request.POST.get("business_id")
        or request.GET.get("business")
    )

    if requested_id:
        try:
            requested_id = int(requested_id)
        except (TypeError, ValueError):
            return None

        membership = memberships.filter(
            business_id=requested_id
        ).first()

        return membership.business if membership else None

    membership = memberships.first()

    return membership.business if membership else None


def employee_list_redirect(business):
    url = reverse("hr:employee_list")
    return redirect(f"{url}?business={business.pk}")


def employee_leave_redirect(business):
    url = reverse("hr:leave_management")
    return redirect(f"{url}?business={business.pk}")


# =========================================================
# EMPLOYEE MANAGEMENT
# =========================================================

@login_required
@role_required("HR", "ADMIN", "OWNER")
def employee_list(request):

    business = get_management_business(request)

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    employees = []
    active_count = 0

    if business:
        employees = list(
            StaffProfile.objects.filter(
                department__business=business,
            )
            .select_related(
                "user",
                "department",
            )
            .order_by("employee_id")
        )

        active_count = sum(
            1
            for employee in employees
            if employee.is_active_employee and employee.user.is_active
        )

    return render(
        request,
        "hr/employee_list.html",
        {
            "business": business,
            "employees": employees,
            "businesses": memberships,
            "active_count": active_count,
        },
    )


@login_required
@role_required("HR", "ADMIN")
def employee_create(request):

    business = get_management_business(request)

    if business is None:
        messages.error(
            request,
            "You do not have access to the selected business.",
        )
        return redirect("hr:employee_list")

    if request.method == "POST":

        form = EmployeeCreateForm(
            request.POST,
            business=business,
        )

        if form.is_valid():

            with transaction.atomic():

                user = User(
                    username=form.cleaned_data["username"],
                    email=form.cleaned_data["email"],
                    phone_number=form.cleaned_data["phone_number"],
                    role=User.Role.STAFF,
                    is_active=True,
                )

                user.set_password(
                    form.cleaned_data["password1"]
                )

                user.save()

                employee = StaffProfile.objects.create(
                    user=user,
                    employee_id=generate_employee_id(),
                    department=form.cleaned_data["department"],
                    designation=form.cleaned_data["designation"],
                    joining_date=form.cleaned_data["joining_date"],
                    is_active_employee=True,
                )

                selected_counters = form.cleaned_data["counters"]

                if selected_counters:
                    user.assigned_counters.add(
                        *selected_counters
                    )

            messages.success(
                request,
                f"Employee created successfully. "
                f"Employee ID: {employee.employee_id}",
            )

            return employee_list_redirect(business)

    else:
        form = EmployeeCreateForm(
            business=business,
        )

    return render(
        request,
        "hr/employee_form.html",
        {
            "form": form,
            "business": business,
        },
    )


@login_required
@role_required("HR", "ADMIN")
@require_POST
def employee_toggle_status(request, employee_id):

    business = get_management_business(request)

    if business is None:
        messages.error(
            request,
            "You do not have access to this business.",
        )
        return redirect("hr:employee_list")

    employee = get_object_or_404(
        StaffProfile.objects.select_related(
            "user",
            "department",
        ),
        employee_id=employee_id,
        department__business=business,
    )

    employee.is_active_employee = not employee.is_active_employee
    employee.user.is_active = employee.is_active_employee

    employee.save(
        update_fields=["is_active_employee"]
    )

    employee.user.save(
        update_fields=["is_active"]
    )

    status = (
        "activated"
        if employee.is_active_employee
        else "deactivated"
    )

    messages.success(
        request,
        f"Employee {employee.employee_id} was {status}.",
    )

    return employee_list_redirect(business)


# =========================================================
# LEAVE MANAGEMENT - ADMIN / OWNER
# =========================================================

@login_required
@role_required("HR", "ADMIN", "OWNER")
def leave_management(request):

    business = get_management_business(request)

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    leave_requests = LeaveRequest.objects.none()

    if business:

        leave_requests = (
            LeaveRequest.objects.filter(
                employee__department__business=business,
            )
            .select_related(
                "employee",
                "employee__user",
                "employee__department",
                "reviewed_by",
            )
            .order_by(
                "status",
                "-created_at",
            )
        )
    pending_count = leave_requests.filter(
        status=LeaveRequest.Status.PENDING
    ).count()
    return render(
        request,
        "hr/leave_management.html",
        {
            "business": business,
            "businesses": memberships,
            "leave_requests": leave_requests,
            "pending_count": pending_count,
        },
    )


@login_required
@role_required("HR", "ADMIN", "OWNER")
@require_POST
def leave_review(request, leave_id):

    business = get_management_business(request)

    if business is None:
        messages.error(
            request,
            "You do not have access to the selected business.",
        )
        return redirect("hr:leave_management")

    action = request.POST.get("action")
    comment = request.POST.get("admin_comment", "").strip()

    if action not in ["approve", "reject"]:
        messages.error(
            request,
            "Invalid leave review action.",
        )
        return employee_leave_redirect(business)

    if action == "reject" and not comment:
        messages.error(
            request,
            "Please provide a reason when rejecting a leave request.",
        )
        return employee_leave_redirect(business)

    with transaction.atomic():

        leave_request = get_object_or_404(
            LeaveRequest.objects.select_for_update().select_related(
                "employee",
                "employee__department",
            ),
            pk=leave_id,
            employee__department__business=business,
        )

        if leave_request.status != LeaveRequest.Status.PENDING:

            messages.warning(
                request,
                "This leave request has already been reviewed.",
            )

            return employee_leave_redirect(business)

        if action == "approve":
            leave_request.status = LeaveRequest.Status.APPROVED

        else:
            leave_request.status = LeaveRequest.Status.REJECTED

        leave_request.admin_comment = comment
        leave_request.reviewed_by = request.user
        leave_request.reviewed_at = timezone.now()

        leave_request.save(
            update_fields=[
                "status",
                "admin_comment",
                "reviewed_by",
                "reviewed_at",
                "updated_at",
            ]
        )

    messages.success(
        request,
        f"Leave request {leave_request.get_status_display().lower()} successfully.",
    )

    return employee_leave_redirect(business)



# =========================================================
# SALARY STRUCTURE MANAGEMENT - ADMIN / OWNER
# =========================================================

def salary_redirect(business):
    url = reverse("hr:salary_management")
    return redirect(f"{url}?business={business.pk}")


@login_required
@role_required("HR", "ADMIN", "OWNER")
def salary_management(request):

    business = get_management_business(request)

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    salary_structures = SalaryStructure.objects.none()
    employees_without_salary = StaffProfile.objects.none()

    if business:
        salary_structures = (
            SalaryStructure.objects.filter(
                business=business,
                employee__department__business=business,
            )
            .select_related(
                "employee",
                "employee__user",
                "employee__department",
            )
            .order_by("employee__employee_id")
        )

        employees_without_salary = (
            StaffProfile.objects.filter(
                department__business=business,
                department__is_active=True,
                is_active_employee=True,
                user__is_active=True,
                salary_structure__isnull=True,
            )
            .select_related("user", "department")
            .order_by("employee_id")
        )

    return render(
        request,
        "hr/salary_management.html",
        {
            "business": business,
            "businesses": memberships,
            "salary_structures": salary_structures,
            "employees_without_salary": employees_without_salary,
        },
    )


@login_required
@role_required("HR", "ADMIN", "OWNER")
def salary_structure_create(request):

    business = get_management_business(request)

    if business is None:
        messages.error(request, "You do not have access to this business.")
        return redirect("hr:salary_management")

    if request.method == "POST":
        form = SalaryStructureForm(
            request.POST,
            business=business,
        )

        if form.is_valid():
            try:
                with transaction.atomic():
                    salary = form.save()

                messages.success(
                    request,
                    f"Salary structure saved for {salary.employee.employee_id}.",
                )

                return salary_redirect(business)

            except Exception:
                messages.error(
                    request,
                    "Unable to save the salary structure. Please verify the employee and salary details.",
                )

    else:
        form = SalaryStructureForm(
            business=business,
        )

    return render(
        request,
        "hr/salary_form.html",
        {
            "form": form,
            "business": business,
            "page_title": "Create Salary Structure",
        },
    )


@login_required
@role_required("HR", "ADMIN", "OWNER")
def salary_structure_edit(request, salary_id):

    business = get_management_business(request)

    if business is None:
        messages.error(request, "You do not have access to this business.")
        return redirect("hr:salary_management")

    salary = get_object_or_404(
        SalaryStructure.objects.select_related(
            "employee",
            "employee__department",
        ),
        pk=salary_id,
        business=business,
        employee__department__business=business,
    )

    if request.method == "POST":
        form = SalaryStructureForm(
            request.POST,
            instance=salary,
            business=business,
        )

        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()

                messages.success(
                    request,
                    "Salary structure updated successfully.",
                )

                return salary_redirect(business)

            except Exception:
                messages.error(
                    request,
                    "Unable to update the salary structure. Please verify the details.",
                )

    else:
        form = SalaryStructureForm(
            instance=salary,
            business=business,
        )

    return render(
        request,
        "hr/salary_form.html",
        {
            "form": form,
            "business": business,
            "salary": salary,
            "page_title": "Edit Salary Structure",
        },
    )


# =========================================================
# BUSINESS WORKING-DAY SETTINGS - ADMIN / OWNER
# =========================================================

@login_required
@role_required("HR", "ADMIN", "OWNER")
def working_days_settings(request):

    business = get_management_business(request)

    if business is None:
        messages.error(request, "You do not have access to this business.")
        return redirect("core:admin_dashboard")

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    if request.method == "POST":
        form = WorkingDaysForm(
            request.POST,
            business=business,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Business working days updated successfully.",
            )

            return redirect(
                f"{reverse('hr:working_days_settings')}?business={business.pk}"
            )

    else:
        form = WorkingDaysForm(business=business)

    return render(
        request,
        "hr/working_days_settings.html",
        {
            "form": form,
            "business": business,
            "businesses": memberships,
        },
    )

# =========================================================
# PAYROLL MANAGEMENT - ADMIN / OWNER
# =========================================================

def payroll_redirect(business):
    url = reverse("hr:payroll_management")
    return redirect(f"{url}?business={business.pk}")


@login_required
@role_required("HR", "ADMIN", "OWNER")
def payroll_management(request):

    business = get_management_business(request)

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    payroll_records = PayrollRecord.objects.none()

    if business:
        payroll_records = (
            PayrollRecord.objects.filter(
                business=business,
                employee__department__business=business,
            )
            .select_related(
                "employee",
                "employee__user",
                "employee__department",
                "created_by",
                "approved_by",
            )
            .order_by(
                "-year",
                "-month",
                "employee__employee_id",
            )
        )

    return render(
        request,
        "hr/payroll_management.html",
        {
            "business": business,
            "businesses": memberships,
            "payroll_records": payroll_records,
            "draft_count": payroll_records.filter(
                status=PayrollRecord.Status.DRAFT
            ).count(),
            "approved_count": payroll_records.filter(
                status=PayrollRecord.Status.APPROVED
            ).count(),
            "paid_count": payroll_records.filter(
                status=PayrollRecord.Status.PAID
            ).count(),
        },
    )


@login_required
@role_required("HR", "ADMIN", "OWNER")
def payroll_generate(request):

    business = get_management_business(request)

    if business is None:
        messages.error(
            request,
            "You do not have access to the selected business.",
        )
        return redirect("hr:payroll_management")

    if request.method == "POST":

        form = PayrollGenerationForm(request.POST)

        if form.is_valid():
            try:
                result = generate_monthly_payroll(
                    business=business,
                    created_by=request.user,
                    year=form.cleaned_data["year"],
                    month=form.cleaned_data["month"],
                )

                messages.success(
                    request,
                    (
                        f"Payroll generation completed. "
                        f"{result['created']} record(s) created, "
                        f"{result['skipped_existing']} existing record(s) skipped, "
                        f"{result['skipped_no_eligible_days']} employee(s) skipped "
                        f"because they had no eligible working days."
                    ),
                )

                return payroll_redirect(business)

            except ValidationError as error:
                if hasattr(error, "messages"):
                    for error_message in error.messages:
                        messages.error(request, error_message)
                else:
                    messages.error(request, str(error))

    else:
        form = PayrollGenerationForm()

    return render(
        request,
        "hr/payroll_generate.html",
        {
            "form": form,
            "business": business,
        },
    )

# =========================================================
# RECALCULATE DRAFT PAYROLL - ADMIN / OWNER
# =========================================================

@login_required
@role_required("HR", "ADMIN", "OWNER")
@require_POST
def payroll_recalculate(request):

    business = get_management_business(request)

    if business is None:
        messages.error(
            request,
            "You do not have access to the selected business.",
        )
        return redirect("hr:payroll_management")

    form = PayrollGenerationForm(request.POST)

    if not form.is_valid():
        for field_errors in form.errors.values():
            for error in field_errors:
                messages.error(request, error)

        return payroll_redirect(business)

    try:
        result = recalculate_draft_payroll(
            business=business,
            year=form.cleaned_data["year"],
            month=form.cleaned_data["month"],
        )

        if result["updated"] > 0:
            messages.success(
                request,
                (
                    f"Draft payroll recalculation completed. "
                    f"{result['updated']} record(s) updated and "
                    f"{result['skipped']} record(s) skipped."
                ),
            )
        else:
            messages.warning(
                request,
                (
                    "No Draft payroll records were recalculated. "
                    f"{result['skipped']} record(s) skipped. "
                    "Check that Draft records and active salary structures exist."
                ),
            )

    except ValidationError as error:
        for error_message in error.messages:
            messages.error(request, error_message)

    return payroll_redirect(business)

# =========================================================
# PAYROLL STATUS WORKFLOW - ADMIN / OWNER
# =========================================================

@login_required
@role_required("ADMIN", "OWNER")
@require_POST
def payroll_update_status(request, payroll_id):

    business = get_management_business(request)

    if business is None:
        messages.error(
            request,
            "You do not have access to this business.",
        )
        return redirect("hr:payroll_management")

    action = request.POST.get("action")

    if action not in ["approve", "mark_paid"]:
        messages.error(
            request,
            "Invalid payroll action.",
        )
        return payroll_redirect(business)

    if action == "mark_paid" and request.user.role != "OWNER":
        raise PermissionDenied(
            "Only the business Owner can mark payroll as paid."
        )

    with transaction.atomic():

        payroll = get_object_or_404(
            PayrollRecord.objects.select_for_update(),
            pk=payroll_id,
            business=business,
            employee__department__business=business,
        )

        if action == "approve":

            if payroll.status != PayrollRecord.Status.DRAFT:
                messages.warning(
                    request,
                    "Only draft payroll records can be approved.",
                )
                return payroll_redirect(business)

            payroll.status = PayrollRecord.Status.APPROVED
            payroll.approved_by = request.user
            payroll.approved_at = timezone.now()

            payroll.save(
                update_fields=[
                    "status",
                    "approved_by",
                    "approved_at",
                    "updated_at",
                ]
            )

        elif action == "mark_paid":

            if payroll.status != PayrollRecord.Status.APPROVED:
                messages.warning(
                    request,
                    "Only approved payroll records can be marked as paid.",
                )
                return payroll_redirect(business)

            payroll.status = PayrollRecord.Status.PAID
            payroll.paid_at = timezone.now()

            payroll.save(
                update_fields=[
                    "status",
                    "paid_at",
                    "updated_at",
                ]
            )

    if action == "approve":
        messages.success(
            request,
            "Payroll approved successfully.",
        )
    else:
        messages.success(
            request,
            "Payroll marked as paid successfully.",
        )

    return payroll_redirect(business)


# =========================================================
# PERSONAL PAYROLL HISTORY - STAFF
# =========================================================

@login_required
@role_required("STAFF")
def employee_payroll_history(request):

    employee = get_object_or_404(
        StaffProfile.objects.select_related(
            "user",
            "department",
        ),
        user=request.user,
    )

    payroll_records = (
        PayrollRecord.objects.filter(
            employee=employee,
        )
        .order_by("-year", "-month")
    )

    return render(
        request,
        "hr/employee_payroll_history.html",
        {
            "employee": employee,
            "payroll_records": payroll_records,
        },
    )
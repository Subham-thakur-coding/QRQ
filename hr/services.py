
import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from hr.models import PayrollRecord, SalaryStructure
from staff.models import Attendance, LeaveRequest, StaffProfile


ZERO = Decimal("0.00")
ONE_HUNDRED = Decimal("100.00")
MONEY_PLACES = Decimal("0.01")


# Fields that can be recalculated in an existing Draft payroll.
PAYROLL_CALCULATION_FIELDS = [
    "basic_salary",
    "house_rent_allowance",
    "transport_allowance",
    "other_allowances",
    "gross_salary",
    "scheduled_working_days",
    "monthly_working_days",
    "present_days",
    "paid_leave_days",
    "unpaid_leave_days",
    "absent_days",
    "per_day_salary",
    "fixed_deductions",
    "unpaid_leave_deduction",
    "absent_deduction",
    "total_deductions",
    "net_salary",
]


def money(value):
    """Round a monetary amount to two decimal places."""
    return Decimal(value).quantize(
        MONEY_PLACES,
        rounding=ROUND_HALF_UP,
    )


def get_month_dates(year, month):
    """Return the first and last date of a calendar month."""
    last_day = calendar.monthrange(year, month)[1]

    return (
        date(year, month, 1),
        date(year, month, last_day),
    )


def get_working_dates(start_date, end_date, working_days):
    """Return configured business working dates within a date range."""
    working_days = set(working_days)

    dates = set()
    current_date = start_date

    while current_date <= end_date:
        if current_date.weekday() in working_days:
            dates.add(current_date)

        current_date += timedelta(days=1)

    return dates



def calculate_employee_payroll(
    employee,
    salary,
    business,
    year,
    month,
    created_by,
    existing_payroll=None,
):
    """
    Calculate one employee's monthly payroll.

    If existing_payroll is supplied, update that existing record.
    Otherwise, prepare a new payroll record.

    Approved unpaid leave and additional absences are deducted.
    Approved paid leave is not deducted.
    Attendance takes priority over leave on the same date.
    """

    month_start, month_end = get_month_dates(year, month)

    working_days = business.working_days

    monthly_dates = get_working_dates(
        month_start,
        month_end,
        working_days,
    )

    monthly_working_days = len(monthly_dates)

    if monthly_working_days == 0:
        raise ValidationError(
            "This business has no working days configured for the selected month."
        )

    eligible_start = month_start

    if employee.joining_date:
        eligible_start = max(
            eligible_start,
            employee.joining_date,
        )

    eligible_start = max(
        eligible_start,
        salary.effective_from,
    )

    if eligible_start > month_end:
        return None

    scheduled_dates = get_working_dates(
        eligible_start,
        month_end,
        working_days,
    )

    scheduled_working_days = len(scheduled_dates)

    if scheduled_working_days == 0:
        return None

    attendance_dates = set(
        Attendance.objects.filter(
            employee=employee,
            date__gte=eligible_start,
            date__lte=month_end,
        ).values_list("date", flat=True)
    )

    present_dates = scheduled_dates.intersection(
        attendance_dates
    )

    approved_leaves = LeaveRequest.objects.filter(
        employee=employee,
        status=LeaveRequest.Status.APPROVED,
        start_date__lte=month_end,
        end_date__gte=eligible_start,
    )

    paid_leave_dates = set()
    unpaid_leave_dates = set()

    for leave in approved_leaves:

        leave_start = max(
            leave.start_date,
            eligible_start,
        )

        leave_end = min(
            leave.end_date,
            month_end,
        )

        leave_dates = get_working_dates(
            leave_start,
            leave_end,
            working_days,
        )

        if leave.leave_type == LeaveRequest.LeaveType.UNPAID:
            unpaid_leave_dates.update(leave_dates)

        else:
            paid_leave_dates.update(leave_dates)

    # Attendance takes priority over leave.
    paid_leave_dates.difference_update(present_dates)
    unpaid_leave_dates.difference_update(present_dates)

    # Unpaid leave takes priority over overlapping paid leave.
    paid_leave_dates.difference_update(unpaid_leave_dates)

    paid_leave_dates.intersection_update(scheduled_dates)
    unpaid_leave_dates.intersection_update(scheduled_dates)

    paid_leave_count = len(paid_leave_dates)
    unpaid_leave_count = len(unpaid_leave_dates)
    present_count = len(present_dates)

    absent_count = (
        scheduled_working_days
        - present_count
        - paid_leave_count
        - unpaid_leave_count
    )

    monthly_gross = salary.monthly_gross_salary

    raw_per_day_salary = (
        monthly_gross / Decimal(monthly_working_days)
    )

    per_day_salary = money(raw_per_day_salary)

    gross_salary = money(
        raw_per_day_salary
        * Decimal(scheduled_working_days)
    )

    fixed_deductions = money(
        salary.fixed_deductions
        * Decimal(scheduled_working_days)
        / Decimal(monthly_working_days)
    )

    unpaid_leave_deduction = money(
        raw_per_day_salary
        * Decimal(unpaid_leave_count)
    )

    absent_deduction = money(
        raw_per_day_salary
        * Decimal(absent_count)
    )

    total_deductions = money(
        fixed_deductions
        + unpaid_leave_deduction
        + absent_deduction
    )

    net_salary = money(
        gross_salary - total_deductions
    )

    payroll_data = {
        "business": business,
        "employee": employee,
        "year": year,
        "month": month,

        "basic_salary": salary.basic_salary,
        "house_rent_allowance": salary.house_rent_allowance,
        "transport_allowance": salary.transport_allowance,
        "other_allowances": salary.other_allowances,

        "monthly_working_days": monthly_working_days,
        "scheduled_working_days": scheduled_working_days,
        "present_days": present_count,
        "paid_leave_days": paid_leave_count,
        "unpaid_leave_days": unpaid_leave_count,
        "absent_days": absent_count,

        "gross_salary": gross_salary,
        "per_day_salary": per_day_salary,
        "fixed_deductions": fixed_deductions,
        "unpaid_leave_deduction": unpaid_leave_deduction,
        "absent_deduction": absent_deduction,
        "total_deductions": total_deductions,
        "net_salary": net_salary,

        "status": PayrollRecord.Status.DRAFT,
        "created_by": created_by,
    }

    if existing_payroll is not None:
        payroll = existing_payroll

        for field, value in payroll_data.items():
            setattr(payroll, field, value)

    else:
        payroll = PayrollRecord(**payroll_data)

    payroll.full_clean()

    return payroll



@transaction.atomic
def generate_monthly_payroll(
    business,
    created_by,
    year,
    month,
):
    """
    Generate draft payroll records for eligible employees.

    Existing employee/month records are never overwritten.
    """

    month_start, month_end = get_month_dates(year, month)

    current_date = timezone.localdate()

    if (year, month) > (
        current_date.year,
        current_date.month,
    ):
        raise ValidationError(
            "Payroll cannot be generated for a future month."
        )

    if not business.working_days:
        raise ValidationError(
            "Configure business working days before generating payroll."
        )

    monthly_working_days = len(
        get_working_dates(
            month_start,
            month_end,
            business.working_days,
        )
    )

    if monthly_working_days == 0:
        raise ValidationError(
            "No working days are configured for this month."
        )

    employees = (
        StaffProfile.objects.filter(
            department__business=business,
            department__is_active=True,
            is_active_employee=True,
            user__is_active=True,
            salary_structure__is_active=True,
            salary_structure__business=business,
        )
        .select_related(
            "user",
            "department",
            "salary_structure",
        )
        .order_by("employee_id")
    )

    created_count = 0
    skipped_existing = 0
    skipped_no_eligible_days = 0

    for employee in employees:

        if PayrollRecord.objects.filter(
            employee=employee,
            year=year,
            month=month,
        ).exists():

            skipped_existing += 1
            continue

        payroll = calculate_employee_payroll(
            employee=employee,
            salary=employee.salary_structure,
            business=business,
            year=year,
            month=month,
            created_by=created_by,
        )

        if payroll is None:
            skipped_no_eligible_days += 1
            continue

        try:
            with transaction.atomic():
                payroll.save()

            created_count += 1

        except IntegrityError:
            skipped_existing += 1

    return {
        "created": created_count,
        "skipped_existing": skipped_existing,
        "skipped_no_eligible_days": skipped_no_eligible_days,
    }


@transaction.atomic
def recalculate_draft_payroll(
    business,
    year,
    month,
):
    """
    Recalculate existing Draft payroll records for one business/month.

    Existing records are updated in place.
    Approved and Paid records are never modified.
    No new payroll records are created.
    """

    month_start, month_end = get_month_dates(year, month)

    current_date = timezone.localdate()

    if (year, month) > (
        current_date.year,
        current_date.month,
    ):
        raise ValidationError(
            "Payroll cannot be recalculated for a future month."
        )

    if not business.working_days:
        raise ValidationError(
            "Configure business working days before recalculating payroll."
        )

    monthly_working_days = len(
        get_working_dates(
            month_start,
            month_end,
            business.working_days,
        )
    )

    if monthly_working_days == 0:
        raise ValidationError(
            "No working days are configured for this month."
        )

    # Lock only PayrollRecord rows.
    # This avoids PostgreSQL's FOR UPDATE error when nullable
    # relationships are included through select_related().
    draft_records = (
        PayrollRecord.objects
        .select_for_update(of=("self",))
        .filter(
            business=business,
            year=year,
            month=month,
            status=PayrollRecord.Status.DRAFT,
            employee__department__business=business,
        )
        .select_related(
            "employee",
            "employee__department",
            "created_by",
        )
        .order_by("employee__employee_id")
    )

    updated_count = 0
    skipped_count = 0

    for existing_payroll in draft_records:

        # Fetch the employee's current salary structure.
        salary = SalaryStructure.objects.filter(
            employee=existing_payroll.employee,
            business=business,
        ).first()

        if salary is None or not salary.is_active:
            skipped_count += 1
            continue

        recalculated = calculate_employee_payroll(
            employee=existing_payroll.employee,
            salary=salary,
            business=business,
            year=year,
            month=month,
            created_by=existing_payroll.created_by,
            existing_payroll=existing_payroll,
        )

        if recalculated is None:
            skipped_count += 1
            continue

        # Check status again before updating.
        if existing_payroll.status != PayrollRecord.Status.DRAFT:
            skipped_count += 1
            continue

        for field in PAYROLL_CALCULATION_FIELDS:
            setattr(
                existing_payroll,
                field,
                getattr(recalculated, field),
            )

        existing_payroll.full_clean()

        existing_payroll.save(
            update_fields=PAYROLL_CALCULATION_FIELDS + [
                "updated_at",
            ]
        )

        updated_count += 1

    return {
        "updated": updated_count,
        "skipped": skipped_count,
    }

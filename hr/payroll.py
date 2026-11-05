import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction

from hr.models import PayrollRecord, SalaryStructure


ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def money(value):
    """Round a monetary value to two decimal places."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def get_working_dates(start_date, end_date, working_days):
    """Return dates falling on the business's configured working days."""
    return {
        date.fromordinal(day_number)
        for day_number in range(
            start_date.toordinal(),
            end_date.toordinal() + 1,
        )
        if date.fromordinal(day_number).weekday() in working_days
    }


@transaction.atomic
def generate_monthly_payroll(business, year, month, created_by):
    """
    Generate draft payroll records for active employees with active
    salary structures belonging to the selected business.

    Existing employee/month records are never overwritten.
    """

    if not 1 <= month <= 12:
        raise ValidationError("Select a valid payroll month.")

    if not 2000 <= year <= date.today().year:
        raise ValidationError("Select a valid payroll year.")

    working_days = set(business.working_days or [])

    if not working_days or any(day not in range(7) for day in working_days):
        raise ValidationError("Configure valid business working days first.")

    month_start = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    month_end = date(year, month, last_day)

    monthly_working_dates = get_working_dates(
        month_start,
        month_end,
        working_days,
    )

    monthly_working_days = len(monthly_working_dates)

    if monthly_working_days == 0:
        raise ValidationError(
            "There are no configured working days in this month."
        )

    salary_structures = SalaryStructure.objects.filter(
        business=business,
        is_active=True,
        employee__is_active_employee=True,
        employee__user__is_active=True,
        employee__department__business=business,
        employee__department__is_active=True,
    ).select_related(
        "employee",
        "employee__user",
        "employee__department",
    ).order_by(
        "employee__employee_id",
    )

    result = {
        "created": 0,
        "already_exists": 0,
        "no_eligible_days": 0,
        "records": [],
    }

    for salary in salary_structures:
        employee = salary.employee

        # Do not create another record for an employee/month.
        if PayrollRecord.objects.filter(
            employee=employee,
            year=year,
            month=month,
        ).exists():
            result["already_exists"] += 1
            continue

        # Determine the first date the employee is eligible for salary.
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
            result["no_eligible_days"] += 1
            continue

        eligible_working_dates = get_working_dates(
            eligible_start,
            month_end,
            working_days,
        )

        scheduled_working_days = len(eligible_working_dates)

        if scheduled_working_days == 0:
            result["no_eligible_days"] += 1
            continue

        # Attendance takes precedence over leave on the same date.
        attendance_dates = set(
            employee.attendance_records.filter(
                date__gte=eligible_start,
                date__lte=month_end,
            ).values_list("date", flat=True)
        )

        present_dates = attendance_dates & eligible_working_dates

        # Only approved leave is considered.
        approved_leaves = employee.leave_requests.filter(
            status="APPROVED",
            start_date__lte=month_end,
            end_date__gte=eligible_start,
        )

        unpaid_leave_dates = set()
        paid_leave_dates = set()

        for leave in approved_leaves:
            leave_start = max(leave.start_date, eligible_start)
            leave_end = min(leave.end_date, month_end)

            leave_working_dates = get_working_dates(
                leave_start,
                leave_end,
                working_days,
            )

            if leave.leave_type == "UNPAID":
                unpaid_leave_dates.update(leave_working_dates)

            else:
                paid_leave_dates.update(leave_working_dates)

        # Attendance always takes priority over leave.
        unpaid_leave_dates -= present_dates
        paid_leave_dates -= present_dates

        # If approved leave records overlap, unpaid leave takes priority.
        paid_leave_dates -= unpaid_leave_dates

        # Ignore dates outside the employee's eligible working period.
        unpaid_leave_dates &= eligible_working_dates
        paid_leave_dates &= eligible_working_dates

        unpaid_leave_days = len(unpaid_leave_dates)
        paid_leave_days = len(paid_leave_dates)
        present_days = len(present_dates)

        # Every remaining scheduled day is an absence.
        absent_days = (
            scheduled_working_days
            - present_days
            - paid_leave_days
            - unpaid_leave_days
        )

        # Full monthly salary components.
        basic_salary = salary.basic_salary
        house_rent_allowance = salary.house_rent_allowance
        transport_allowance = salary.transport_allowance
        other_allowances = salary.other_allowances

        monthly_gross = (
            basic_salary
            + house_rent_allowance
            + transport_allowance
            + other_allowances
        )

        # Keep full precision for calculations; round stored amounts.
        daily_rate = monthly_gross / Decimal(monthly_working_days)

        prorated_gross = money(
            daily_rate * Decimal(scheduled_working_days)
        )

        prorated_fixed_deductions = money(
            salary.fixed_deductions
            * Decimal(scheduled_working_days)
            / Decimal(monthly_working_days)
        )

        unpaid_deduction = money(
            daily_rate * Decimal(unpaid_leave_days)
        )

        absent_deduction = money(
            daily_rate * Decimal(absent_days)
        )

        total_deductions = (
            prorated_fixed_deductions
            + unpaid_deduction
            + absent_deduction
        )

        net_salary = prorated_gross - total_deductions

        payroll, created = PayrollRecord.objects.get_or_create(
            employee=employee,
            year=year,
            month=month,
            defaults={
                "business": business,

                # Monthly salary snapshot.
                "basic_salary": basic_salary,
                "house_rent_allowance": house_rent_allowance,
                "transport_allowance": transport_allowance,
                "other_allowances": other_allowances,
                "gross_salary": prorated_gross,

                # Working-day and attendance snapshot.
                "monthly_working_days": monthly_working_days,
                "scheduled_working_days": scheduled_working_days,
                "present_days": present_days,
                "paid_leave_days": paid_leave_days,
                "unpaid_leave_days": unpaid_leave_days,
                "absent_days": absent_days,

                # Deduction snapshot.
                "per_day_salary": money(daily_rate),
                "fixed_deductions": prorated_fixed_deductions,
                "unpaid_leave_deduction": unpaid_deduction,
                "absent_deduction": absent_deduction,
                "total_deductions": total_deductions,
                "net_salary": net_salary,

                "created_by": created_by,
                "status": PayrollRecord.Status.DRAFT,
            },
        )

        if created:
            result["created"] += 1
            result["records"].append(payroll)
        else:
            result["already_exists"] += 1

    return result

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


ZERO = Decimal("0.00")


class SalaryStructure(models.Model):
    """
    Current monthly salary configuration for one employee.
    Historical salary values are preserved in PayrollRecord snapshots.
    """

    business = models.ForeignKey(
        "core.Business",
        on_delete=models.CASCADE,
        related_name="salary_structures",
    )

    employee = models.OneToOneField(
        "staff.StaffProfile",
        on_delete=models.CASCADE,
        related_name="salary_structure",
    )

    basic_salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
    )

    house_rent_allowance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
    )

    transport_allowance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
    )

    other_allowances = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
    )

    fixed_deductions = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=[MinValueValidator(ZERO)],
    )

    effective_from = models.DateField()

    is_active = models.BooleanField(default=True)

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["employee__employee_id"]

    def clean(self):
        super().clean()

        if self.employee_id and self.business_id:
            employee = self.employee

            if not employee.department_id:
                raise ValidationError({
                    "employee": "Assign the employee to a department before configuring salary."
                })

            if employee.department.business_id != self.business_id:
                raise ValidationError({
                    "employee": "The employee must belong to the selected business."
                })

    @property
    def monthly_gross_salary(self):
        return (
            self.basic_salary
            + self.house_rent_allowance
            + self.transport_allowance
            + self.other_allowances
        )

    def __str__(self):
        return f"{self.employee.employee_id} - Salary Structure"


class PayrollRecord(models.Model):

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        APPROVED = "APPROVED", "Approved"
        PAID = "PAID", "Paid"

    business = models.ForeignKey(
        "core.Business",
        on_delete=models.PROTECT,
        related_name="payroll_records",
    )

    employee = models.ForeignKey(
        "staff.StaffProfile",
        on_delete=models.PROTECT,
        related_name="payroll_records",
    )

    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()

    # Salary snapshot
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2)
    house_rent_allowance = models.DecimalField(max_digits=12, decimal_places=2)
    transport_allowance = models.DecimalField(max_digits=12, decimal_places=2)
    other_allowances = models.DecimalField(max_digits=12, decimal_places=2)

    gross_salary = models.DecimalField(max_digits=12, decimal_places=2)

    # Attendance snapshot
    scheduled_working_days = models.PositiveSmallIntegerField(default=0)
    monthly_working_days = models.PositiveSmallIntegerField(default=0)
    present_days = models.PositiveSmallIntegerField(default=0)
    paid_leave_days = models.PositiveSmallIntegerField(default=0)
    unpaid_leave_days = models.PositiveSmallIntegerField(default=0)
    absent_days = models.PositiveSmallIntegerField(default=0)

    # Calculation snapshot
    per_day_salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
    )

    fixed_deductions = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
    )

    unpaid_leave_deduction = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
    )

    absent_deduction = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
    )

    total_deductions = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
    )

    net_salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_payroll_records",
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_payroll_records",
    )

    approved_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    admin_comment = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-year", "-month", "employee__employee_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "year", "month"],
                name="unique_employee_monthly_payroll",
            ),
            models.CheckConstraint(
                condition=Q(month__gte=1, month__lte=12),
                name="payroll_month_between_1_and_12",
            ),
        ]

    def clean(self):
        super().clean()

        if self.employee_id and self.business_id:
            employee = self.employee

            if not employee.department_id:
                raise ValidationError({
                    "employee": "The employee must have an assigned department."
                })

            if employee.department.business_id != self.business_id:
                raise ValidationError({
                    "employee": "The employee must belong to the selected business."
                })

    def __str__(self):
        return (
            f"{self.employee.employee_id} - "
            f"{self.month:02d}/{self.year}"
        )

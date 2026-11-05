
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import models
from django.utils import timezone

from counters.models import Counter
from departments.models import Department
from staff.models import StaffProfile
from hr.models import SalaryStructure
from core.models import Business


User = get_user_model()


class EmployeeCreateForm(forms.Form):

    username = forms.CharField(
        max_length=150,
        label="Username",
        widget=forms.TextInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "Staff login username",
        }),
    )

    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "employee@example.com",
        }),
    )

    phone_number = forms.CharField(
        max_length=20,
        required=False,
        label="Phone number",
        widget=forms.TextInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "Phone number",
        }),
    )

    password1 = forms.CharField(
        label="Temporary password",
        widget=forms.PasswordInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "Set an initial password",
        }),
    )

    password2 = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "Confirm initial password",
        }),
    )

    department = forms.ModelChoiceField(
        queryset=Department.objects.none(),
        label="Department",
        widget=forms.Select(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
        }),
    )

    designation = forms.CharField(
        max_length=120,
        label="Designation",
        widget=forms.TextInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "Example: Receptionist",
        }),
    )

    joining_date = forms.DateField(
        label="Joining date",
        widget=forms.DateInput(attrs={
            "type": "date",
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
        }),
    )

    counters = forms.ModelMultipleChoiceField(
        queryset=Counter.objects.none(),
        required=False,
        label="Assigned counters",
        widget=forms.SelectMultiple(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "size": "4",
        }),
        help_text="Optional. Hold Ctrl to select multiple counters.",
    )

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)

        self.business = business

        self.fields["department"].queryset = Department.objects.filter(
            business=business,
            is_active=True,
        ).order_by("name")

        self.fields["counters"].queryset = Counter.objects.filter(
            department__business=business,
            department__is_active=True,
            is_active=True,
        ).select_related(
            "department"
        ).order_by(
            "department__name",
            "name",
        )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()

        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError(
                "This username is already registered."
            )

        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "This email address is already registered."
            )

        return email

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        department = cleaned_data.get("department")
        counters = cleaned_data.get("counters")

        if password1 and password2:
            if password1 != password2:
                self.add_error(
                    "password2",
                    "The passwords do not match.",
                )
            else:
                try:
                    validate_password(password2)
                except forms.ValidationError as error:
                    self.add_error("password2", error)

        if department and department.business_id != self.business.pk:
            self.add_error(
                "department",
                "Select a department belonging to this business.",
            )

        if department and counters:
            for counter in counters:
                if counter.department_id != department.pk:
                    self.add_error(
                        "counters",
                        "All selected counters must belong to the selected department.",
                    )
                    break

        return cleaned_data






class SalaryStructureForm(forms.ModelForm):

    class Meta:
        model = SalaryStructure
        fields = [
            "employee",
            "basic_salary",
            "house_rent_allowance",
            "transport_allowance",
            "other_allowances",
            "fixed_deductions",
            "effective_from",
            "notes",
        ]

        widgets = {
            "employee": forms.Select(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            }),
            "basic_salary": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "step": "0.01",
                "min": "0",
            }),
            "house_rent_allowance": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "step": "0.01",
                "min": "0",
            }),
            "transport_allowance": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "step": "0.01",
                "min": "0",
            }),
            "other_allowances": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "step": "0.01",
                "min": "0",
            }),
            "fixed_deductions": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "step": "0.01",
                "min": "0",
            }),
            "effective_from": forms.DateInput(attrs={
                "type": "date",
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            }),
            "notes": forms.Textarea(attrs={
                "rows": 3,
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            }),
        }

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)

        self.business = business

        employees = StaffProfile.objects.filter(
            department__business=business,
            department__is_active=True,
            is_active_employee=True,
            user__is_active=True,
        ).select_related(
            "user",
            "department",
        ).order_by(
            "employee_id",
        )

        if self.instance and self.instance.pk:
            employees = employees.filter(
                models.Q(salary_structure__isnull=True)
                | models.Q(pk=self.instance.employee_id)
            )
        else:
            employees = employees.filter(
                salary_structure__isnull=True,
            )

        self.fields["employee"].queryset = employees

    def clean_employee(self):
        employee = self.cleaned_data["employee"]

        if not employee.department_id:
            raise forms.ValidationError(
                "Assign this employee to a department first."
            )

        if employee.department.business_id != self.business.pk:
            raise forms.ValidationError(
                "Select an employee belonging to this business."
            )

        return employee

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.business = self.business

        if commit:
            instance.full_clean()
            instance.save()
            self.save_m2m()

        return instance


class WorkingDaysForm(forms.Form):

    WEEKDAYS = [
        ("0", "Monday"),
        ("1", "Tuesday"),
        ("2", "Wednesday"),
        ("3", "Thursday"),
        ("4", "Friday"),
        ("5", "Saturday"),
        ("6", "Sunday"),
    ]

    working_days = forms.MultipleChoiceField(
        choices=WEEKDAYS,
        required=True,
        widget=forms.CheckboxSelectMultiple,
        error_messages={
            "required": "Select at least one working day.",
        },
    )

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)

        self.business = business

        if not args and "initial" not in kwargs:
            self.initial["working_days"] = [
                str(day)
                for day in business.working_days
            ]

    def save(self):
        self.business.working_days = sorted(
            int(day)
            for day in self.cleaned_data["working_days"]
        )

        self.business.full_clean()
        self.business.save(update_fields=["working_days", "updated_at"])

        return self.business

class PayrollGenerationForm(forms.Form):

    MONTH_CHOICES = [
        (1, "January"),
        (2, "February"),
        (3, "March"),
        (4, "April"),
        (5, "May"),
        (6, "June"),
        (7, "July"),
        (8, "August"),
        (9, "September"),
        (10, "October"),
        (11, "November"),
        (12, "December"),
    ]

    month = forms.TypedChoiceField(
        choices=MONTH_CHOICES,
        coerce=int,
        label="Payroll month",
        widget=forms.Select(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
        }),
    )

    year = forms.IntegerField(
        min_value=2000,
        label="Payroll year",
        widget=forms.NumberInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "min": "2000",
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        current_date = timezone.localdate()

        self.fields["year"].max_value = current_date.year
        self.fields["year"].initial = current_date.year
        self.fields["month"].initial = current_date.month

    def clean(self):
        cleaned_data = super().clean()

        month = cleaned_data.get("month")
        year = cleaned_data.get("year")

        if month and year:
            current_date = timezone.localdate()

            if (year, month) > (current_date.year, current_date.month):
                raise forms.ValidationError(
                    "Payroll cannot be generated for a future month."
                )

        return cleaned_data

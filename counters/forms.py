from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from departments.models import Department
from counters.models import Counter
from staff.models import StaffProfile


User = get_user_model()


class CounterForm(forms.ModelForm):

    class Meta:
        model = Counter
        fields = [
            "department",
            "name",
            "code",
            "assigned_staff",
            "is_active",
        ]

        widgets = {
            "department": forms.Select(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            }),
            "name": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "e.g. Reception Counter 1",
            }),
            "code": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "e.g. REC-01",
            }),
            "assigned_staff": forms.SelectMultiple(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "size": 6,
            }),
            "is_active": forms.CheckboxInput(attrs={
                "class": "h-4 w-4 rounded border app-border text-indigo-600",
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.business = business

        self.fields["department"].queryset = Department.objects.filter(
            business=business,
            is_active=True,
        ).order_by("name")

        eligible_staff = Q(
            role="STAFF",
            is_active=True,
            staff_profile__is_active_employee=True,
            staff_profile__department__business=business,
            staff_profile__department__is_active=True,
        )

        # Keep existing assignments visible during editing,
        # even if an employee is no longer eligible.
        if self.instance.pk:
            existing_staff_ids = self.instance.assigned_staff.values_list(
                "pk",
                flat=True,
            )
            eligible_staff |= Q(pk__in=existing_staff_ids)

        self.fields["assigned_staff"].queryset = User.objects.filter(
            eligible_staff
        ).select_related(
            "staff_profile",
            "staff_profile__department",
        ).distinct().order_by("username")

        self.fields["assigned_staff"].help_text = (
            "Select one or more active employees from this business. "
            "Hold Ctrl to select multiple employees. "
            "Remove any employees who are no longer eligible."
        )

    def clean_department(self):
        department = self.cleaned_data["department"]

        if department.business_id != self.business.pk:
            raise forms.ValidationError(
                "Select a department belonging to this business."
            )

        if not department.is_active:
            raise forms.ValidationError(
                "Counters can only belong to active departments."
            )

        return department

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        department = self.cleaned_data.get("department")

        if not department:
            return code

        existing = Counter.objects.filter(
            department=department,
            code__iexact=code,
        )

        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)

        if existing.exists():
            raise forms.ValidationError(
                "This counter code is already used in this department."
            )

        return code

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean_assigned_staff(self):
        assigned_staff = self.cleaned_data["assigned_staff"]

        for staff in assigned_staff:
            try:
                profile = staff.staff_profile
            except StaffProfile.DoesNotExist:
                raise forms.ValidationError(
                    "Every assigned user must have a staff profile."
                )

            if (
                staff.role != "STAFF"
                or not staff.is_active
                or not profile.is_active_employee
                or profile.department_id is None
                or profile.department.business_id != self.business.pk
                or not profile.department.is_active
            ):
                raise forms.ValidationError(
                    "Only active employees belonging to this business "
                    "can be assigned."
                )

        return assigned_staff

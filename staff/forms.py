
from django import forms
from django.utils import timezone

from staff.models import Attendance, LeaveRequest, StaffProfile


FORM_CONTROL_CLASS = (
    "w-full rounded-lg border app-border app-surface "
    "px-3 py-2.5 text-sm app-text"
)


class LeaveRequestForm(forms.ModelForm):

    class Meta:
        model = LeaveRequest

        fields = [
            "leave_type",
            "start_date",
            "end_date",
            "reason",
        ]

        widgets = {
            "leave_type": forms.Select(
                attrs={"class": FORM_CONTROL_CLASS}
            ),
            "start_date": forms.DateInput(
                attrs={
                    "type": "date",
                    "class": FORM_CONTROL_CLASS,
                }
            ),
            "end_date": forms.DateInput(
                attrs={
                    "type": "date",
                    "class": FORM_CONTROL_CLASS,
                }
            ),
            "reason": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Explain why you need leave...",
                    "class": FORM_CONTROL_CLASS,
                }
            ),
        }

    def clean(self):
        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")

        if start_date and start_date < timezone.localdate():
            self.add_error(
                "start_date",
                "Leave cannot start in the past.",
            )

        if start_date and end_date and end_date < start_date:
            self.add_error(
                "end_date",
                "End date cannot be earlier than start date.",
            )

        return cleaned_data


class AttendanceCorrectionForm(forms.ModelForm):

    class Meta:
        model = Attendance

        fields = [
            "employee",
            "date",
            "check_in",
            "check_out",
        ]

        widgets = {
            "employee": forms.Select(
                attrs={"class": FORM_CONTROL_CLASS}
            ),
            "date": forms.DateInput(
                format="%Y-%m-%d",
                attrs={
                    "type": "date",
                    "class": FORM_CONTROL_CLASS,
                },
            ),
            "check_in": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={
                    "type": "datetime-local",
                    "class": FORM_CONTROL_CLASS,
                },
            ),
            "check_out": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={
                    "type": "datetime-local",
                    "class": FORM_CONTROL_CLASS,
                },
            ),
        }

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)

        self.business = business

        self.fields["employee"].queryset = (
            StaffProfile.objects.filter(
                department__business=business,
                is_active_employee=True,
                user__is_active=True,
            )
            .select_related("user", "department")
            .order_by("employee_id")
        )

        self.fields["employee"].label_from_instance = (
            lambda employee: (
                f"{employee.employee_id} - "
                f"{employee.user.get_full_name() or employee.user.username}"
            )
        )

    def clean_date(self):
        attendance_date = self.cleaned_data["date"]

        if attendance_date > timezone.localdate():
            raise forms.ValidationError(
                "Attendance cannot be recorded for a future date."
            )

        return attendance_date

    def clean(self):
        cleaned_data = super().clean()

        employee = cleaned_data.get("employee")
        attendance_date = cleaned_data.get("date")
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")

        if employee and employee.department_id is None:
            self.add_error(
                "employee",
                "This employee must be assigned to a department first.",
            )

        if check_in and attendance_date:
            check_in_date = (
                timezone.localtime(check_in).date()
                if timezone.is_aware(check_in)
                else check_in.date()
            )

            if check_in_date != attendance_date:
                self.add_error(
                    "check_in",
                    "Check-in date must match the attendance date.",
                )

        if check_out and attendance_date:
            check_out_date = (
                timezone.localtime(check_out).date()
                if timezone.is_aware(check_out)
                else check_out.date()
            )

            if check_out_date != attendance_date:
                self.add_error(
                    "check_out",
                    "Check-out date must match the attendance date.",
                )

        if check_in and check_out and check_out < check_in:
            self.add_error(
                "check_out",
                "Check-out must be later than or equal to check-in.",
            )

        return cleaned_data

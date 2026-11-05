from django import forms

from departments.models import Department, Service


class DepartmentForm(forms.ModelForm):

    class Meta:
        model = Department
        fields = [
            "name",
            "code",
            "description",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "e.g. General Medicine",
            }),
            "code": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "e.g. GEN",
            }),
            "description": forms.Textarea(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "rows": 3,
                "placeholder": "Department description",
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()

        existing = Department.objects.filter(
            business=self.business,
            code__iexact=code,
        )

        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)

        if existing.exists():
            raise forms.ValidationError(
                "This department code is already used in this business."
            )

        return code

    def clean_name(self):
        return self.cleaned_data["name"].strip()


class ServiceForm(forms.ModelForm):

    class Meta:
        model = Service
        fields = [
            "name",
            "description",
            "estimated_duration",
            "fee",
            "sort_order",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "e.g. General Consultation",
            }),
            "description": forms.Textarea(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "rows": 3,
                "placeholder": "Service description",
            }),
            "estimated_duration": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "min": 1,
            }),
            "fee": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "min": 0,
                "step": "0.01",
            }),
            "sort_order": forms.NumberInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "min": 0,
            }),
        }

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean_estimated_duration(self):
        duration = self.cleaned_data["estimated_duration"]

        if duration < 1:
            raise forms.ValidationError(
                "Estimated duration must be at least 1 minute."
            )

        return duration

    def clean_fee(self):
        fee = self.cleaned_data["fee"]

        if fee < 0:
            raise forms.ValidationError(
                "Service fee cannot be negative."
            )

        return fee


from django import forms
from departments.models import Service


class VisitBookingForm(forms.Form):
    service = forms.ModelChoiceField(
        queryset=Service.objects.none(),
        empty_label="Choose a service",
        widget=forms.Select(
            attrs={
                "class": "form-control",
            }
        ),
    )

    customer_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": "Optional notes",
                "class": "form-control resize-y",
            }
        ),
    )

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)

        if business:
            self.fields["service"].queryset = (
                Service.objects.filter(
                    department__business=business,
                    department__is_active=True,
                    is_active=True,
                )
                .select_related("department")
                .order_by(
                    "department__name",
                    "sort_order",
                    "name",
                )
            )

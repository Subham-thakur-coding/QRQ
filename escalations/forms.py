
from django import forms

from core.models import Business
from visits.models import Visit

from .models import Escalation


class EscalationForm(forms.ModelForm):

    business = forms.ModelChoiceField(
        queryset=Business.objects.filter(is_active=True),
        empty_label="Select clinic",
        widget=forms.Select(attrs={
            "class": "w-full rounded-xl border border-gray-700 bg-gray-800 px-4 py-3 text-white focus:border-indigo-500 focus:outline-none",
        }),
    )

    visit = forms.ModelChoiceField(
        queryset=Visit.objects.none(),
        required=False,
        empty_label="No specific visit",
        widget=forms.Select(attrs={
            "class": "w-full rounded-xl border border-gray-700 bg-gray-800 px-4 py-3 text-white focus:border-indigo-500 focus:outline-none",
        }),
    )

    class Meta:
        model = Escalation

        fields = [
            "business",
            "visit",
            "category",
            "subject",
            "description",
        ]

        widgets = {
            "category": forms.Select(attrs={
                "class": "w-full rounded-xl border border-gray-700 bg-gray-800 px-4 py-3 text-white focus:border-indigo-500 focus:outline-none",
            }),

            "subject": forms.TextInput(attrs={
                "class": "w-full rounded-xl border border-gray-700 bg-gray-800 px-4 py-3 text-white focus:border-indigo-500 focus:outline-none",
                "placeholder": "Briefly describe your issue",
                "maxlength": "200",
            }),

            "description": forms.Textarea(attrs={
                "class": "w-full rounded-xl border border-gray-700 bg-gray-800 px-4 py-3 text-white focus:border-indigo-500 focus:outline-none",
                "rows": 5,
                "placeholder": "Explain your complaint in detail...",
                "minlength": "10",
            }),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.user = user

        if user is not None:
            self.fields["visit"].queryset = ( # type: ignore
                Visit.objects
                .filter(
                    customer__user=user,
                    business__is_active=True,
                )
                .select_related(
                    "business",
                    "department",
                    "service",
                )
                .order_by("-created_at")
            )

    def clean(self):
        cleaned_data = super().clean()

        business = cleaned_data.get("business")
        visit = cleaned_data.get("visit")

        if visit and business:
            if visit.business_id != business.pk:
                self.add_error(
                    "visit",
                    "The selected visit does not belong to this clinic.",
                )

            if self.user and visit.customer.user_id != self.user.pk:
                self.add_error(
                    "visit",
                    "You cannot raise an escalation for another customer's visit.",
                )

        return cleaned_data

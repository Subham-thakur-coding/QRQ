
from django import forms

from accounts.models import User
from .models import CustomerProfile


class CustomerProfileForm(forms.Form):
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={
            "class": "form-control",
            "placeholder": "Enter your email",
        }),
    )

    phone_number = forms.CharField(
        label="Phone number",
        max_length=20,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Enter your phone number",
        }),
    )

    date_of_birth = forms.DateField(
        label="Date of birth",
        required=False,
        widget=forms.DateInput(attrs={
            "class": "form-control",
            "type": "date",
        }),
    )

    address = forms.CharField(
        label="Address",
        required=False,
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 3,
            "placeholder": "Enter your address",
        }),
    )

    emergency_contact_name = forms.CharField(
        label="Emergency contact name",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={
            "class": "form-control",
        }),
    )

    emergency_contact_phone = forms.CharField(
        label="Emergency contact phone",
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={
            "class": "form-control",
        }),
    )

    def __init__(self, *args, user, profile, **kwargs):
        self.user = user
        self.profile = profile

        if not args and not kwargs.get("data"):
            kwargs["initial"] = {
                "email": user.email,
                "phone_number": user.phone_number,
                "date_of_birth": profile.date_of_birth,
                "address": profile.address,
                "emergency_contact_name": profile.emergency_contact_name,
                "emergency_contact_phone": profile.emergency_contact_phone,
            }

        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(
            email__iexact=email
        ).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError(
                "This email address is already registered."
            )

        return email

    def save(self):
        self.user.email = self.cleaned_data["email"]
        self.user.phone_number = self.cleaned_data["phone_number"]
        self.user.save(update_fields=["email", "phone_number", "updated_at"])

        self.profile.date_of_birth = self.cleaned_data["date_of_birth"]
        self.profile.address = self.cleaned_data["address"]
        self.profile.emergency_contact_name = (
            self.cleaned_data["emergency_contact_name"]
        )
        self.profile.emergency_contact_phone = (
            self.cleaned_data["emergency_contact_phone"]
        )
        self.profile.save()

        return self.profile

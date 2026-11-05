from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from core.models import Business, BusinessMembership


User = get_user_model()


class OwnerAccountProvisionForm(forms.Form):

    ROLE_CHOICES = (
        (User.Role.ADMIN, "Admin"),
        (User.Role.HR, "HR"),
    )

    business = forms.ModelChoiceField(
        queryset=Business.objects.none(),
        label="Business",
        widget=forms.Select(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
        }),
    )

    role = forms.ChoiceField(
        choices=ROLE_CHOICES,
        label="Account role",
        widget=forms.Select(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
        }),
    )

    username = forms.CharField(
        max_length=150,
        label="Username",
        widget=forms.TextInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "Login username",
        }),
    )

    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={
            "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            "placeholder": "name@example.com",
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

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)

        owned_business_ids = BusinessMembership.objects.filter(
            user=owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
            business__is_active=True,
        ).values_list(
            "business_id",
            flat=True,
        )

        self.fields["business"].queryset = Business.objects.filter(
            pk__in=owned_business_ids,
            is_active=True,
        ).order_by("name")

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

        return cleaned_data


class BusinessProfileForm(forms.ModelForm):

    class Meta:
        model = Business
        fields = [
            "name",
            "business_type",
            "phone",
            "email",
            "address",
            "upi_id",
            "upi_payee_name",
            "currency",
            "timezone",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "Business name",
            }),
            "business_type": forms.Select(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
            }),
            "phone": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "Business phone number",
            }),
            "email": forms.EmailInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "business@example.com",
            }),
            "address": forms.Textarea(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "rows": 3,
                "placeholder": "Business address",
            }),
            "upi_id": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "example@upi",
            }),
            "upi_payee_name": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "UPI account holder name",
            }),
            "currency": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text uppercase",
                "maxlength": 3,
                "placeholder": "INR",
            }),
            "timezone": forms.TextInput(attrs={
                "class": "w-full rounded-lg border app-border app-surface px-3 py-2.5 text-sm app-text",
                "placeholder": "Asia/Kolkata",
            }),
        }

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean_phone(self):
        return self.cleaned_data["phone"].strip()

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_upi_id(self):
        return self.cleaned_data["upi_id"].strip()

    def clean_upi_payee_name(self):
        return self.cleaned_data["upi_payee_name"].strip()

    def clean_currency(self):
        currency = self.cleaned_data["currency"].strip().upper()

        if len(currency) != 3 or not currency.isalpha() or not currency.isascii():
            raise forms.ValidationError(
                "Enter a valid three-letter currency code, such as INR."
            )

        return currency

    def clean_timezone(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        timezone_name = self.cleaned_data["timezone"].strip()

        try:
            ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError):
            raise forms.ValidationError(
                "Enter a valid timezone, such as Asia/Kolkata."
            )

        return timezone_name

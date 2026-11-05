
from django.db import models
from django.utils.text import slugify
from django.core.exceptions import ValidationError


def default_working_days():
    # Monday to Saturday; Sunday is off.
    return [0, 1, 2, 3, 4, 5]


def validate_working_days(value):
    if not isinstance(value, list):
        raise ValidationError("Working days must be a list.")

    if not value:
        raise ValidationError("At least one working day must be selected.")

    if any(type(day) is not int or day not in range(7) for day in value):
        raise ValidationError(
            "Working days must contain valid weekday numbers (0-6)."
        )

    if len(value) != len(set(value)):
        raise ValidationError("Working days cannot contain duplicates.")


class Business(models.Model):

    class BusinessType(models.TextChoices):
        CLINIC = "CLINIC", "Clinic"
        HOSPITAL = "HOSPITAL", "Hospital"
        SALON = "SALON", "Salon"
        SERVICE = "SERVICE", "Service Business"
        OTHER = "OTHER", "Other"

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)

    business_type = models.CharField(
        max_length=20,
        choices=BusinessType.choices,
        default=BusinessType.CLINIC,
    )

    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)

    upi_id = models.CharField(max_length=100, blank=True)
    upi_payee_name = models.CharField(max_length=200, blank=True)

    currency = models.CharField(max_length=3, default="INR")
    timezone = models.CharField(max_length=50, default="Asia/Kolkata")

    working_days = models.JSONField(
        default=default_working_days,
        validators=[validate_working_days],
        help_text="Weekly working days: Monday=0 through Sunday=6.",
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)

        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name_plural = "Businesses"
        ordering = ["name"]


class BusinessMembership(models.Model):

    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        ADMIN = "ADMIN", "Admin"
        HR = "HR", "HR"

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name="memberships",
    )

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="business_memberships",
    )

    role = models.CharField(
        max_length=10,
        choices=Role.choices,
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["business", "role", "user"]
        constraints = [
            models.UniqueConstraint(
                fields=["business", "user"],
                name="unique_business_membership",
            ),
            models.UniqueConstraint(
                fields=["business"],
                condition=models.Q(role="OWNER"),
                name="one_owner_per_business",
            ),
        ]

    def clean(self):
        super().clean()

        if self.user_id and self.role:
            expected_roles = {
                self.Role.OWNER: "OWNER",
                self.Role.ADMIN: "ADMIN",
                self.Role.HR: "HR",
            }

            expected_role = expected_roles.get(self.role)

            if expected_role is None:
                raise ValidationError({
                    "role": "Invalid business membership role."
                })

            if self.user.role != expected_role:
                raise ValidationError({
                    "user": (
                        f"The selected user must have the "
                        f"{expected_role} account role."
                    )
                })

    def __str__(self):
        return (
            f"{self.business.name} - "
            f"{self.user.username} ({self.role})"
        )

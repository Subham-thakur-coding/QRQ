
import uuid

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied

from accounts.models import User
from staff.models import StaffProfile


@admin.register(User)
class UserAdmin(BaseUserAdmin):

    list_display = (
        "username",
        "email",
        "phone_number",
        "role",
        "is_active",
        "is_staff",
        "created_at",
    )

    list_filter = (
        "role",
        "is_active",
        "is_staff",
    )

    search_fields = (
        "username",
        "email",
        "phone_number",
    )

    ordering = ("-created_at",)

    fieldsets = (
        ("Account Information", {
            "fields": (
                "username",
                "password",
            )
        }),
        ("Personal Information", {
            "fields": (
                "email",
                "phone_number",
            )
        }),
        ("QRQ Role & Permissions", {
            "fields": (
                "role",
                "is_active",
                "is_staff",
                "is_superuser",
                "groups",
                "user_permissions",
            )
        }),
        ("Important Dates", {
            "fields": (
                "last_login",
                "date_joined",
            )
        }),
    )

    add_fieldsets = (
        ("Create User Account", {
            "classes": ("wide",),
            "fields": (
                "username",
                "email",
                "phone_number",
                "role",
                "password1",
                "password2",
                "is_active",
                "is_staff",
            ),
        }),
    )

    readonly_fields = (
        "last_login",
        "date_joined",
    )

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "role" and not request.user.is_superuser:
            kwargs["choices"] = [
                (User.Role.CUSTOMER, "Customer"),
                (User.Role.STAFF, "Staff"),
            ]

        return super().formfield_for_choice_field(
            db_field, request, **kwargs
        )

    def save_model(self, request, obj, form, change):

        if not request.user.is_superuser:

            if obj.role in (
                User.Role.HR,
                User.Role.ADMIN,
                User.Role.OWNER,
            ):
                raise PermissionDenied(
                    "Only an authorized provisioning process can create "
                    "HR, Admin, or Owner accounts."
                )

            obj.is_staff = False
            obj.is_superuser = False

        if obj.role == User.Role.STAFF:
            obj.is_staff = False
            obj.is_superuser = False

        super().save_model(request, obj, form, change)

        if obj.role == User.Role.STAFF:
            StaffProfile.objects.get_or_create(
                user=obj,
                defaults={
                    "employee_id": (
                        f"EMP-{uuid.uuid4().hex[:8].upper()}"
                    ),
                    "is_active_employee": True,
                },
            )

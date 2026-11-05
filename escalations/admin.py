
from django.contrib import admin

from .models import Escalation


@admin.register(Escalation)
class EscalationAdmin(admin.ModelAdmin):

    list_display = (
        "tracking_id",
        "subject",
        "business",
        "customer",
        "category",
        "priority",
        "status",
        "assigned_to",
        "created_at",
    )

    list_filter = (
        "business",
        "category",
        "priority",
        "status",
        "created_at",
    )

    search_fields = (
        "tracking_id",
        "subject",
        "customer__user__username",
        "assigned_to__username",
    )

    readonly_fields = (
        "tracking_id",
        "created_at",
        "updated_at",
        "resolved_at",
    )

    list_select_related = (
        "business",
        "customer",
        "assigned_to",
    )

    ordering = ("-created_at",)

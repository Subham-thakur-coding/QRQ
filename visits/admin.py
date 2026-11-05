from django.contrib import admin
from .models import Visit


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = (
        "visit_id", "customer", "business",
        "department", "service", "status", "created_at"
    )
    list_filter = ("business", "department", "status")
    search_fields = (
        "customer__user__username",
        "customer__user__email",
    )
    readonly_fields = ("visit_id", "created_at", "updated_at")
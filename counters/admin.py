
from django.contrib import admin

from .models import Counter


@admin.register(Counter)
class CounterAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "code",
        "department",
        "assigned_staff_list",
        "is_active",
    )

    list_filter = (
        "department",
        "is_active",
    )

    search_fields = (
        "name",
        "code",
        "department__name",
        "assigned_staff__username",
    )

    filter_horizontal = (
        "assigned_staff",
    )

    list_select_related = (
        "department",
    )

    @admin.display(description="Assigned Staff")
    def assigned_staff_list(self, obj):
        return ", ".join(
            obj.assigned_staff.values_list("username", flat=True)
        ) or "No staff assigned"

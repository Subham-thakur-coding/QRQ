from django.contrib import admin
from .models import QueueSequence, QueueTicket


@admin.register(QueueSequence)
class QueueSequenceAdmin(admin.ModelAdmin):
    list_display = ("business", "department", "queue_date", "next_number")
    list_filter = ("business", "department", "queue_date")


@admin.register(QueueTicket)
class QueueTicketAdmin(admin.ModelAdmin):
    list_display = (
        "display_token", "visit", "department",
        "counter", "status", "queue_date"
    )
    list_filter = ("business", "department", "status", "queue_date")
    search_fields = ("visit__customer__user__username",)
    readonly_fields = ("created_at", "updated_at")

from django.contrib import admin

from .models import Invoice, PaymentAudit


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):

    list_display = (
        "invoice_number",
        "visit",
        "business",
        "amount",
        "payment_status",
        "created_by",
        "created_at",
    )

    list_filter = (
        "business",
        "payment_status",
        "created_at",
    )

    search_fields = (
        "invoice_number",
        "transaction_reference",
        "visit__customer__user__username",
    )

    readonly_fields = (
        "invoice_number",
        "created_at",
        "updated_at",
        "approved_at",
        "rejected_at",
    )


@admin.register(PaymentAudit)
class PaymentAuditAdmin(admin.ModelAdmin):

    list_display = (
        "invoice",
        "actor",
        "action",
        "previous_status",
        "new_status",
        "created_at",
    )

    list_filter = ("action", "created_at")

    search_fields = (
        "invoice__invoice_number",
        "actor__username",
        "transaction_reference",
    )

    readonly_fields = (
        "invoice",
        "actor",
        "action",
        "previous_status",
        "new_status",
        "transaction_reference",
        "note",
        "created_at",
    )

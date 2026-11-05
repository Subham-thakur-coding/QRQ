
import uuid

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from core.models import Business
from visits.models import Visit


class Invoice(models.Model):

    class PaymentStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        NOT_REQUIRED = "NOT_REQUIRED", "No Payment Required"

    invoice_number = models.CharField(
        max_length=40,
        unique=True,
        editable=False,
    )

    visit = models.OneToOneField(
        Visit,
        on_delete=models.PROTECT,
        related_name="invoice",
    )

    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        related_name="invoices",
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    currency = models.CharField(max_length=3, default="INR")

    upi_id_snapshot = models.CharField(max_length=100, blank=True)
    payee_name_snapshot = models.CharField(max_length=200, blank=True)

    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )

    transaction_reference = models.CharField(
        max_length=100,
        blank=True,
    )

    verification_note = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_invoices",
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approved_invoices",
        null=True,
        blank=True,
    )

    approved_at = models.DateTimeField(null=True, blank=True)

    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="rejected_invoices",
        null=True,
        blank=True,
    )

    rejected_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["business", "payment_status"]),
        ]

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            self.invoice_number = f"QRQ-{uuid.uuid4().hex[:12].upper()}"

        super().save(*args, **kwargs)

    def __str__(self):
        return self.invoice_number


class PaymentAudit(models.Model):

    class Action(models.TextChoices):
        INVOICE_CREATED = "INVOICE_CREATED", "Invoice Created"
        REFERENCE_SUBMITTED = "REFERENCE_SUBMITTED", "Reference Submitted"
        PAYMENT_APPROVED = "PAYMENT_APPROVED", "Payment Approved"
        PAYMENT_REJECTED = "PAYMENT_REJECTED", "Payment Rejected"

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_audit_actions",
    )

    action = models.CharField(
        max_length=30,
        choices=Action.choices,
    )

    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)

    transaction_reference = models.CharField(max_length=100, blank=True)
    note = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.invoice.invoice_number} - {self.get_action_display()}"


import uuid

from django.conf import settings
from django.core.validators import MinLengthValidator
from django.db import models


class Escalation(models.Model):

    class Category(models.TextChoices):
        QUEUE_DELAY = "QUEUE_DELAY", "Queue Delay"
        STAFF_BEHAVIOUR = "STAFF_BEHAVIOUR", "Staff Behaviour"
        BILLING = "BILLING", "Billing Issue"
        SERVICE_QUALITY = "SERVICE_QUALITY", "Service Quality"
        DOCUMENT_ISSUE = "DOCUMENT_ISSUE", "Document Issue"
        OTHER = "OTHER", "Other"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_REVIEW = "IN_REVIEW", "In Review"
        RESOLVED = "RESOLVED", "Resolved"
        REJECTED = "REJECTED", "Rejected"

    # Unique customer-facing tracking number.
    tracking_id = models.CharField(
        max_length=30,
        unique=True,
        editable=False,
        blank=True,
    )

    # Business and customer relationships.
    business = models.ForeignKey(
        "core.Business",
        on_delete=models.PROTECT,
        related_name="escalations",
    )

    customer = models.ForeignKey(
        "customers.CustomerProfile",
        on_delete=models.PROTECT,
        related_name="escalations",
    )

    # Optional visit association.
    visit = models.ForeignKey(
        "visits.Visit",
        on_delete=models.PROTECT,
        related_name="escalations",
        null=True,
        blank=True,
    )

    # Complaint information.
    category = models.CharField(
        max_length=30,
        choices=Category.choices,
    )

    subject = models.CharField(
        max_length=200,
    )

    description = models.TextField(
        validators=[MinLengthValidator(10)],
    )

    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )

    # Escalation workflow.
    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="assigned_escalations",
        null=True,
        blank=True,
        limit_choices_to={
            "role": "STAFF",
        },
    )

    # Internal investigation notes.
    internal_notes = models.TextField(blank=True)

    # Customer-visible resolution.
    resolution_message = models.TextField(blank=True)

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    # Timestamps.
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["business", "status"],
                name="escal_business_status_idx",
            ),
            models.Index(
                fields=["customer", "-created_at"],
                name="escal_customer_date_idx",
            ),
            models.Index(
                fields=["assigned_to", "status"],
                name="escal_staff_status_idx",
            ),
        ]

    def save(self, *args, **kwargs):

        if not self.tracking_id:
            self.tracking_id = (
                f"QRQ-ESC-{uuid.uuid4().hex[:12].upper()}"
            )

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.tracking_id} - {self.subject}"





class EscalationAudit(models.Model):

    class Action(models.TextChoices):
        PRIORITY_CHANGED = "PRIORITY_CHANGED", "Priority Changed"
        STAFF_ASSIGNED = "STAFF_ASSIGNED", "Staff Assigned"
        STAFF_REASSIGNED = "STAFF_REASSIGNED", "Staff Reassigned"
        STAFF_UNASSIGNED = "STAFF_UNASSIGNED", "Staff Unassigned"
        STATUS_CHANGED = "STATUS_CHANGED", "Complaint Status Changed"
        INTERNAL_NOTE_ADDED = "INTERNAL_NOTE_ADDED", "Internal Note Added"

    escalation = models.ForeignKey(
        Escalation,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="escalation_audit_actions",
    )

    action = models.CharField(
        max_length=25,
        choices=Action.choices,
    )

    # Priority history
    previous_priority = models.CharField(
        max_length=10,
        choices=Escalation.Priority.choices,
        blank=True,
    )

    new_priority = models.CharField(
        max_length=10,
        choices=Escalation.Priority.choices,
        blank=True,
    )

    # Staff assignment history
    previous_assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="escalation_previous_assignments",
        null=True,
        blank=True,
    )

    new_assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="escalation_new_assignments",
        null=True,
        blank=True,
    )

    # Complaint status history
    previous_status = models.CharField(
        max_length=15,
        choices=Escalation.Status.choices,
        blank=True,
    )

    new_status = models.CharField(
        max_length=15,
        choices=Escalation.Status.choices,
        blank=True,
    )

    # Used for private internal notes and additional audit information.
    note = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"{self.escalation.tracking_id} - "
            f"{self.get_action_display()}"
        )

import uuid

from django.db import models
from customers.models import CustomerProfile
from core.models import Business
from departments.models import Department, Service


class Visit(models.Model):

    class Status(models.TextChoices):
        REGISTERED = "REGISTERED", "Registered"
        WAITING = "WAITING", "Waiting"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    visit_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        related_name="visits",
    )

    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.PROTECT,
        related_name="visits",
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="visits",
    )

    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name="visits",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.REGISTERED,
    )

    customer_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["business", "status"]),
            models.Index(fields=["customer", "-created_at"]),
        ]

    def __str__(self):
        return f"Visit {self.visit_id} - {self.customer.user.username}"
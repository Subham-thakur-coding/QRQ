from django.db import models
from core.models import Business
from departments.models import Department
from counters.models import Counter
from visits.models import Visit


class QueueSequence(models.Model):
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name="queue_sequences",
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        related_name="queue_sequences",
    )

    queue_date = models.DateField()
    next_number = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "department", "queue_date"],
                name="unique_daily_queue_sequence",
            )
        ]

    def __str__(self):
        return f"{self.department.name} - {self.queue_date}"


class QueueTicket(models.Model):

    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        CALLED = "CALLED", "Called"
        ACCEPTED = "ACCEPTED", "Accepted"
        NO_SHOW = "NO_SHOW", "No Show"
        IN_SERVICE = "IN_SERVICE", "In Service"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    visit = models.OneToOneField(
        Visit,
        on_delete=models.PROTECT,
        related_name="queue_ticket",
    )

    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        related_name="queue_tickets",
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="queue_tickets",
    )

    counter = models.ForeignKey(
        Counter,
        on_delete=models.PROTECT,
        related_name="queue_tickets",
        null=True,
        blank=True,
    )

    queue_date = models.DateField()
    token_number = models.PositiveIntegerField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.WAITING,
    )

    called_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    service_started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["queue_date", "token_number"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "business",
                    "department",
                    "queue_date",
                    "token_number",
                ],
                name="unique_daily_queue_token",
            )
        ]
        indexes = [
            models.Index(fields=["business", "department", "queue_date", "status"]),
        ]

    @property
    def display_token(self):
        return f"{self.department.code}-{self.token_number:03d}"

    def __str__(self):
        return self.display_token
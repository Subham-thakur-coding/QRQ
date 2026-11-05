from django.conf import settings
from django.db import models
from departments.models import Department


class Counter(models.Model):

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="counters",
    )

    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20)

    assigned_staff = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="assigned_counters",
        limit_choices_to={"role": "STAFF"},
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["department", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["department", "code"],
                name="unique_counter_code_per_department",
            )
        ]

    def __str__(self):
        return f"{self.name} - {self.department.name}"
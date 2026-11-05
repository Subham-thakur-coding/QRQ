from django.db import models
from django.core.validators import MinValueValidator
from core.models import Business


class Department(models.Model):
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name="departments",
    )

    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["business", "code"],
                name="unique_department_code_per_business",
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.business.name})"


class Service(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="services",
    )

    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)

    estimated_duration = models.PositiveIntegerField(
        default=15,
        validators=[MinValueValidator(1)],
        help_text="Estimated service duration in minutes.",
    )

    fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0, # type: ignore
        validators=[MinValueValidator(0)],
    )

    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return f"{self.name} - {self.department.name}"
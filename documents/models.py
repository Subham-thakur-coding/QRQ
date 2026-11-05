
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models


private_document_storage = FileSystemStorage(
    location=settings.PRIVATE_DOCUMENT_ROOT,
    base_url=None,
)


def validate_document_file(uploaded_file):
    max_size = 10 * 1024 * 1024  # 10 MB

    if uploaded_file.size > max_size:
        raise ValidationError("File size cannot exceed 10 MB.")

    extension = Path(uploaded_file.name).suffix.lower()

    allowed_extensions = {".pdf", ".jpg", ".jpeg", ".png"}

    if extension not in allowed_extensions:
        raise ValidationError(
            "Only PDF, JPG, JPEG and PNG files are allowed."
        )

    # Check the actual file signature, not just its extension.
    header = uploaded_file.read(16)
    uploaded_file.seek(0)

    valid_signatures = {
        ".pdf": lambda data: data.startswith(b"%PDF-"),
        ".jpg": lambda data: data.startswith(b"\xff\xd8\xff"),
        ".jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
        ".png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    }

    if not valid_signatures[extension](header):
        raise ValidationError(
            "The uploaded file does not match its file extension."
        )


def document_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()

    return (
        f"documents/{instance.visit.business_id}/"
        f"{instance.visit.visit_id}/"
        f"{uuid.uuid4().hex}{extension}"
    )


class CustomerDocument(models.Model):

    class DocumentType(models.TextChoices):
        PRESCRIPTION = "PRESCRIPTION", "Prescription"
        LAB_REPORT = "LAB_REPORT", "Lab Report"
        MEDICAL_REPORT = "MEDICAL_REPORT", "Medical Report"
        OTHER = "OTHER", "Other Document"

    visit = models.ForeignKey(
        "visits.Visit",
        on_delete=models.PROTECT,
        related_name="documents",
    )

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_customer_documents",
    )

    title = models.CharField(max_length=150)

    document_type = models.CharField(
        max_length=20,
        choices=DocumentType.choices,
        default=DocumentType.OTHER,
    )

    file = models.FileField(
        storage=private_document_storage,
        upload_to=document_upload_path,
        validators=[validate_document_file],
        max_length=500,
    )

    original_filename = models.CharField(max_length=255)

    description = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["visit", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.title} - {self.visit.visit_id}"

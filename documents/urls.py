
from django.urls import path

from . import views

app_name = "documents"

urlpatterns = [
    path(
        "",
        views.customer_documents,
        name="customer_documents",
    ),
    path(
        "upload/<uuid:visit_id>/",
        views.staff_upload_document,
        name="staff_upload",
    ),
    path(
        "download/<int:document_id>/",
        views.download_document,
        name="download",
    ),
]

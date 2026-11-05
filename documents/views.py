
import mimetypes
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache

from accounts.decorators import role_required
from queues.models import QueueTicket
from visits.models import Visit

from .forms import CustomerDocumentUploadForm
from .models import CustomerDocument


def staff_can_access_visit(user, visit):
    """
    Staff can access a visit only when:
    - Their account is active.
    - Their role is STAFF.
    - Their employee profile is active.
    - They are assigned to the active counter handling the visit.
    - The counter, department and business are active.
    """

    if (
        not user.is_authenticated
        or not user.is_active
        or getattr(user, "role", None) != "STAFF"
    ):
        return False

    ticket = (
        QueueTicket.objects
        .select_related(
            "counter",
            "counter__department",
            "counter__department__business",
        )
        .filter(visit=visit)
        .first()
    )

    if not ticket or not ticket.counter:
        return False

    counter = ticket.counter

    if (
        not counter.is_active
        or not counter.department.is_active
        or not counter.department.business.is_active
    ):
        return False

    if (
        counter.department_id != visit.department_id
        or ticket.business_id != visit.business_id
        or ticket.department_id != visit.department_id
    ):
        return False

    return counter.assigned_staff.filter(
        pk=user.pk,
        role="STAFF",
        is_active=True,
        staff_profile__is_active_employee=True,
    ).exists()


@login_required
@role_required("STAFF")
def staff_upload_document(request, visit_id):
    visit = get_object_or_404(
        Visit.objects.select_related(
            "business",
            "department",
            "service",
            "customer__user",
        ),
        visit_id=visit_id,
    )

    if not staff_can_access_visit(request.user, visit):
        raise Http404("Visit not found.")

    if request.method == "POST":
        form = CustomerDocumentUploadForm(request.POST, request.FILES)

        if form.is_valid():
            uploaded_file = form.cleaned_data["file"]

            document = form.save(commit=False)
            document.visit = visit
            document.uploaded_by = request.user
            document.original_filename = Path(
                uploaded_file.name
            ).name[:255]

            document.save()

            messages.success(
                request,
                "Customer document uploaded successfully.",
            )

            return redirect(
                "documents:staff_upload",
                visit_id=visit.visit_id,
            )
    else:
        form = CustomerDocumentUploadForm()

    documents = (
        CustomerDocument.objects
        .filter(visit=visit)
        .select_related("uploaded_by")
    )

    return render(
        request,
        "documents/staff_upload.html",
        {
            "visit": visit,
            "form": form,
            "documents": documents,
        },
    )


@login_required
@role_required("CUSTOMER")
def customer_documents(request):
    documents = (
        CustomerDocument.objects
        .filter(visit__customer__user=request.user)
        .select_related(
            "visit",
            "visit__business",
            "visit__department",
            "uploaded_by",
        )
    )

    return render(
        request,
        "documents/customer_documents.html",
        {
            "documents": documents,
        },
    )


@login_required
@never_cache
def download_document(request, document_id):
    document = get_object_or_404(
        CustomerDocument.objects.select_related(
            "visit",
            "visit__customer__user",
        ),
        pk=document_id,
    )

    is_customer_owner = (
        request.user.is_active
        and request.user.role == "CUSTOMER"
        and document.visit.customer.user_id == request.user.pk
    )

    is_assigned_staff = (
        request.user.role == "STAFF"
        and staff_can_access_visit(request.user, document.visit)
    )

    if not (is_customer_owner or is_assigned_staff):
        raise Http404("Document not found.")

    try:
        file_handle = document.file.open("rb")
    except (OSError, ValueError):
        raise Http404("Document file is unavailable.")

    filename = Path(document.original_filename).name
    extension = Path(filename).suffix.lower()

    allowed_content_types = {
        ".pdf": "application/pdf",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }

    content_type = allowed_content_types.get(
        extension,
        mimetypes.guess_type(filename)[0] or "application/octet-stream",
    )

    response = FileResponse(
        file_handle,
        as_attachment=True,
        filename=filename,
        content_type=content_type,
    )

    response["Cache-Control"] = "private, no-store, no-cache, must-revalidate"
    response["Pragma"] = "no-cache"
    response["X-Content-Type-Options"] = "nosniff"

    return response

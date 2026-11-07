
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse

from accounts.decorators import role_required
from billing.models import Invoice
from core.models import Business
from customers.models import CustomerProfile
from queues.models import QueueTicket
from queues.services import create_queue_ticket
from queues.utils import get_queue_position
from queues.snapshots import get_customer_queue_snapshot

from .forms import VisitBookingForm
from .models import Visit


@login_required
@role_required("CUSTOMER")
def book_visit(request, business_slug):
    business = get_object_or_404(
        Business,
        slug=business_slug,
        is_active=True,
    )

    customer, created = CustomerProfile.objects.get_or_create(
        user=request.user,
    )

    form = VisitBookingForm(
        request.POST or None,
        business=business,
    )

    if request.method == "POST" and form.is_valid():
        service = form.cleaned_data["service"]

        with transaction.atomic():
            visit = Visit.objects.create(
                business=business,
                customer=customer,
                department=service.department,
                service=service,
                customer_notes=form.cleaned_data["customer_notes"],
            )

            create_queue_ticket(visit)

        messages.success(
            request,
            "Your visit and queue token have been created.",
        )
        return redirect("visits:token", visit_id=visit.visit_id)

    return render(
        request,
        "visits/book_visit.html",
        {
            "business": business,
            "form": form,
        },
    )


@login_required
@role_required("CUSTOMER")
def token_detail(request, visit_id):
    visit = get_object_or_404(
        Visit.objects.select_related(
            "business",
            "department",
            "service",
        ),
        visit_id=visit_id,
        customer__user=request.user,
    )

    ticket = get_object_or_404(
        QueueTicket.objects.select_related("counter"),
        visit=visit,
    )

    position = get_queue_position(ticket)

    return render(
        request,
        "visits/token_detail.html",
        {
            "visit": visit,
            "ticket": ticket,
            "position": position,
        },
    )

@login_required
@role_required("CUSTOMER")
def token_snapshot(request, visit_id):
    snapshot = get_customer_queue_snapshot(
        visit_id,
        request.user.id,
    )

    if snapshot is None:
        return JsonResponse(
            {"error": "Queue information not found."},
            status=404,
        )

    return JsonResponse(snapshot)

@login_required
@role_required("CUSTOMER")
def visit_history(request):
    visits = list(
        Visit.objects.filter(
            customer__user=request.user,
        ).select_related(
            "business",
            "department",
            "service",
        ).order_by("-created_at")
    )

    visit_ids = [visit.pk for visit in visits]

    tickets = QueueTicket.objects.filter(
        visit_id__in=visit_ids,
    ).select_related("counter")

    invoices = Invoice.objects.filter(
        visit_id__in=visit_ids,
    )

    ticket_map = {
        ticket.visit_id: ticket
        for ticket in tickets
    }

    invoice_map = {
        invoice.visit_id: invoice
        for invoice in invoices
    }

    visit_rows = [
        {
            "visit": visit,
            "ticket": ticket_map.get(visit.pk),
            "invoice": invoice_map.get(visit.pk),
        }
        for visit in visits
    ]

    return render(
        request,
        "visits/visit_history.html",
        {
            "visit_rows": visit_rows,
            "total_visits": len(visits),
        },
    )


@login_required
@role_required("CUSTOMER")
def visit_detail(request, visit_id):
    visit = get_object_or_404(
        Visit.objects.select_related(
            "business",
            "department",
            "service",
        ),
        visit_id=visit_id,
        customer__user=request.user,
    )

    ticket = (
        QueueTicket.objects
        .filter(visit=visit)
        .select_related("counter")
        .first()
    )

    invoice = Invoice.objects.filter(
        visit=visit,
    ).first()

    return render(
        request,
        "visits/visit_detail.html",
        {
            "visit": visit,
            "ticket": ticket,
            "invoice": invoice,
        },
    )

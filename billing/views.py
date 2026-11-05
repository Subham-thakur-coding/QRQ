
import base64
from io import BytesIO
from urllib.parse import urlencode
from xml.sax.saxutils import escape

import qrcode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_cache_control
from django.views.decorators.http import require_POST

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from accounts.decorators import role_required
from billing.models import Invoice
from billing.services import (
    submit_payment_reference,
    verify_payment,
)


def make_upi_qr(invoice):
    """Generate a UPI QR image locally."""

    if not invoice.upi_id_snapshot or invoice.amount <= 0:
        return None

    upi_parameters = urlencode({
        "pa": invoice.upi_id_snapshot,
        "pn": invoice.payee_name_snapshot,
        "am": str(invoice.amount),
        "cu": invoice.currency,
        "tn": f"Invoice {invoice.invoice_number}",
    })

    upi_uri = f"upi://pay?{upi_parameters}"

    qr = qrcode.make(upi_uri)

    buffer = BytesIO()
    qr.save(buffer, format="PNG")

    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")

    return f"data:image/png;base64,{encoded}"


def private_response(response):
    """Prevent private billing information from being cached."""

    patch_cache_control(
        response,
        private=True,
        no_store=True,
        no_cache=True,
        must_revalidate=True,
    )

    return response


@login_required
@role_required("CUSTOMER")
def customer_invoices(request):
    invoices = (
        Invoice.objects
        .filter(visit__customer__user=request.user)
        .select_related(
            "business",
            "visit__service",
            "visit__department",
        )
        .order_by("-created_at")
    )

    response = render(request, "billing/customer_invoices.html", {
        "invoices": invoices,
    })

    return private_response(response)


@login_required
@role_required("CUSTOMER")
def invoice_detail(request, invoice_id):
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            "business",
            "visit__customer__user",
            "visit__service",
            "visit__department",
        ),
        pk=invoice_id,
        visit__customer__user=request.user,
    )

    response = render(request, "billing/invoice_detail.html", {
        "invoice": invoice,
        "upi_qr": make_upi_qr(invoice),
    })

    return private_response(response)


@login_required
@role_required("CUSTOMER")
@require_POST
def submit_payment(request, invoice_id):

    # Confirm ownership before processing the submitted reference.
    invoice = get_object_or_404(
        Invoice.objects.filter(
            pk=invoice_id,
            visit__customer__user=request.user,
        )
    )

    reference = request.POST.get("reference", "").strip()

    try:
        submit_payment_reference(
            invoice_id=invoice.pk,
            customer=request.user,
            reference=reference,
        )

        messages.success(
            request,
            "Payment reference submitted. Staff will verify your payment.",
        )

    except ValueError as error:
        messages.error(request, str(error))

    return redirect("billing:invoice_detail", invoice_id=invoice.pk)


@login_required
@role_required("STAFF")
def staff_payments(request):
    invoices = (
        Invoice.objects
        .filter(
            visit__queue_ticket__counter__assigned_staff=request.user,
            visit__queue_ticket__counter__assigned_staff__is_active=True,
            visit__queue_ticket__counter__assigned_staff__staff_profile__is_active_employee=True,
            visit__queue_ticket__counter__is_active=True,
            visit__queue_ticket__counter__department__is_active=True,
            visit__queue_ticket__counter__department__business__is_active=True,
            payment_status=Invoice.PaymentStatus.PENDING,
        )
        .select_related(
            "business",
            "visit__customer__user",
            "visit__service",
            "visit__queue_ticket__counter",
        )
        .distinct()
        .order_by("-created_at")
    )

    response = render(request, "billing/staff_payments.html", {
        "invoices": invoices,
    })

    return private_response(response)


@login_required
@role_required("STAFF")
@require_POST
def payment_verification(request, invoice_id):

    # Restrict access to invoices assigned to this active employee
    # through an active counter, department and business.
    invoice = get_object_or_404(
        Invoice.objects.filter(
            pk=invoice_id,
            visit__queue_ticket__counter__assigned_staff=request.user,
            visit__queue_ticket__counter__assigned_staff__is_active=True,
            visit__queue_ticket__counter__assigned_staff__staff_profile__is_active_employee=True,
            visit__queue_ticket__counter__is_active=True,
            visit__queue_ticket__counter__department__is_active=True,
            visit__queue_ticket__counter__department__business__is_active=True,
        )
    )

    action = request.POST.get("action")
    note = request.POST.get("note", "")

    if action not in ("approve", "reject"):
        messages.error(request, "Invalid payment action.")
        return redirect("billing:staff_payments")

    try:
        verify_payment(
            invoice_id=invoice.pk,
            verified_by=request.user,
            approve=(action == "approve"),
            note=note,
        )

        if action == "approve":
            messages.success(
                request,
                "Payment approved successfully.",
            )
        else:
            messages.warning(
                request,
                "Payment rejected.",
            )

    except ValueError as error:
        messages.error(request, str(error))

    return redirect("billing:staff_payments")


@login_required
@role_required("CUSTOMER")
def invoice_pdf(request, invoice_id):

    # Customers can download only their own finalized invoices.
    # Pending and rejected invoices are not downloadable.
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            "business",
            "visit__customer__user",
            "visit__service",
            "visit__department",
        ),
        pk=invoice_id,
        visit__customer__user=request.user,
        payment_status__in=[
            Invoice.PaymentStatus.APPROVED,
            Invoice.PaymentStatus.NOT_REQUIRED,
        ],
    )

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "InvoiceTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#4338CA"),
        spaceAfter=15,
    )

    normal = styles["Normal"]

    story = []

    story.append(Paragraph("NETVIBE QRQ", title_style))
    story.append(Paragraph("SERVICE INVOICE", styles["Heading2"]))
    story.append(Spacer(1, 8 * mm))

    business = invoice.business
    customer = invoice.visit.customer.user

    details = [
        ["Invoice Number", invoice.invoice_number],
        ["Business", business.name],
        ["Business Address", business.address or "Not provided"],
        ["Business Phone", business.phone or "Not provided"],
        ["Customer", customer.get_full_name() or customer.username],
        ["Customer Email", customer.email],
        ["Service", invoice.visit.service.name],
        ["Department", invoice.visit.department.name],
        [
            "Visit Date",
            invoice.visit.created_at.strftime("%d %b %Y, %I:%M %p"),
        ],
        [
            "Invoice Date",
            invoice.created_at.strftime("%d %b %Y, %I:%M %p"),
        ],
        ["Payment Status", invoice.get_payment_status_display()],
        [
            "Transaction Reference",
            invoice.transaction_reference or "Not submitted",
        ],
    ]

    safe_details = [
        [
            Paragraph(escape(str(label)), normal),
            Paragraph(escape(str(value)), normal),
        ]
        for label, value in details
    ]

    table = Table(
        safe_details,
        colWidths=[48 * mm, 112 * mm],
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF2FF")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))

    story.append(table)
    story.append(Spacer(1, 12 * mm))

    amount = f"{invoice.currency} {invoice.amount:,.2f}"

    story.append(Paragraph(
        f"<b>Total Amount: {escape(amount)}</b>",
        styles["Heading2"],
    ))

    story.append(Spacer(1, 8 * mm))

    story.append(Paragraph(
        "This invoice is generated electronically by NetVibe QRQ.",
        normal,
    ))

    document.build(story)

    pdf = buffer.getvalue()
    buffer.close()

    response = HttpResponse(
        pdf,
        content_type="application/pdf",
    )

    response["Content-Disposition"] = (
        f'attachment; filename="{invoice.invoice_number}.pdf"'
    )

    return private_response(response)

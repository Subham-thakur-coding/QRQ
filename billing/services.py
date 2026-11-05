
from django.db import transaction
from django.utils import timezone

from billing.models import Invoice, PaymentAudit
from queues.models import QueueTicket


@transaction.atomic
def create_invoice_for_visit(visit, created_by):
    """
    Create one invoice for a completed visit.
    Repeated calls return the existing invoice.
    """

    visit = (
        type(visit).objects
        .select_for_update()
        .select_related("business", "service")
        .get(pk=visit.pk)
    )

    if visit.status != "COMPLETED":
        raise ValueError("Invoice can only be generated for completed visits.")

    existing = Invoice.objects.filter(visit=visit).first()

    if existing:
        return existing, False

    amount = visit.service.fee

    status = (
        Invoice.PaymentStatus.NOT_REQUIRED
        if amount == 0
        else Invoice.PaymentStatus.PENDING
    )

    invoice = Invoice.objects.create(
        visit=visit,
        business=visit.business,
        amount=amount,
        currency=visit.business.currency,
        upi_id_snapshot=visit.business.upi_id,
        payee_name_snapshot=visit.business.upi_payee_name,
        payment_status=status,
        created_by=created_by,
    )

    PaymentAudit.objects.create(
        invoice=invoice,
        actor=created_by,
        action=PaymentAudit.Action.INVOICE_CREATED,
        new_status=status,
        note="Automatically generated after service completion.",
    )

    return invoice, True


@transaction.atomic
def submit_payment_reference(invoice_id, customer, reference):
    """
    Allow the invoice owner to submit a payment reference.
    A rejected payment can be resubmitted.
    """

    if (
        getattr(customer, "role", None) != "CUSTOMER"
        or not customer.is_active
    ):
        raise ValueError("Only active customers can submit payment references.")

    invoice = (
        Invoice.objects
        .select_for_update()
        .select_related("visit__customer__user")
        .filter(pk=invoice_id)
        .first()
    )

    if invoice is None:
        raise ValueError("Invoice not found.")

    if invoice.visit.customer.user_id != customer.pk:
        raise ValueError("You cannot update this invoice.")

    if invoice.payment_status not in (
        Invoice.PaymentStatus.PENDING,
        Invoice.PaymentStatus.REJECTED,
    ):
        raise ValueError("This invoice is not eligible for payment submission.")

    if not isinstance(reference, str):
        raise ValueError("Enter a valid transaction reference.")

    reference = reference.strip()

    if not reference:
        raise ValueError("Enter a valid transaction reference.")

    if len(reference) > 100:
        raise ValueError("Transaction reference is too long.")

    previous_status = invoice.payment_status

    if previous_status == Invoice.PaymentStatus.REJECTED:
        invoice.payment_status = Invoice.PaymentStatus.PENDING
        invoice.rejected_by = None
        invoice.rejected_at = None
        invoice.verification_note = ""

    invoice.transaction_reference = reference

    invoice.save(update_fields=[
        "payment_status",
        "transaction_reference",
        "rejected_by",
        "rejected_at",
        "verification_note",
        "updated_at",
    ])

    PaymentAudit.objects.create(
        invoice=invoice,
        actor=customer,
        action=PaymentAudit.Action.REFERENCE_SUBMITTED,
        previous_status=previous_status,
        new_status=invoice.payment_status,
        transaction_reference=reference,
        note=(
            "Customer resubmitted payment reference after rejection."
            if previous_status == Invoice.PaymentStatus.REJECTED
            else "Customer submitted payment reference."
        ),
    )

    return invoice


@transaction.atomic
def verify_payment(invoice_id, verified_by, approve, note=""):
    """
    Verify payment only when an active employee is assigned
    to an active counter handling this invoice.
    """

    if (
        getattr(verified_by, "role", None) != "STAFF"
        or not verified_by.is_active
    ):
        raise ValueError("Only active authorized staff can verify payments.")

    invoice = (
        Invoice.objects
        .select_for_update()
        .filter(pk=invoice_id)
        .first()
    )

    if invoice is None:
        raise ValueError("Invoice not found.")

    assigned_counter_exists = QueueTicket.objects.filter(
        visit_id=invoice.visit_id,
        business_id=invoice.business_id,
        counter__is_active=True,
        counter__department__is_active=True,
        counter__department__business__is_active=True,
        counter__assigned_staff=verified_by,
        counter__assigned_staff__is_active=True,
        counter__assigned_staff__staff_profile__is_active_employee=True,
    ).exists()

    if not assigned_counter_exists:
        raise ValueError(
            "You are not authorized to verify this invoice."
        )

    if invoice.payment_status != Invoice.PaymentStatus.PENDING:
        raise ValueError("Only pending payments can be verified.")

    if not invoice.transaction_reference:
        raise ValueError(
            "The customer has not submitted a transaction reference."
        )

    if not isinstance(note, str):
        note = ""

    note = note.strip()

    previous_status = invoice.payment_status
    now = timezone.now()

    if approve:
        invoice.payment_status = Invoice.PaymentStatus.APPROVED
        invoice.approved_by = verified_by
        invoice.approved_at = now

        invoice.rejected_by = None
        invoice.rejected_at = None

        action = PaymentAudit.Action.PAYMENT_APPROVED

    else:
        invoice.payment_status = Invoice.PaymentStatus.REJECTED
        invoice.rejected_by = verified_by
        invoice.rejected_at = now

        invoice.approved_by = None
        invoice.approved_at = None

        action = PaymentAudit.Action.PAYMENT_REJECTED

    invoice.verification_note = note

    invoice.save(update_fields=[
        "payment_status",
        "approved_by",
        "approved_at",
        "rejected_by",
        "rejected_at",
        "verification_note",
        "updated_at",
    ])

    PaymentAudit.objects.create(
        invoice=invoice,
        actor=verified_by,
        action=action,
        previous_status=previous_status,
        new_status=invoice.payment_status,
        transaction_reference=invoice.transaction_reference,
        note=note,
    )

    return invoice

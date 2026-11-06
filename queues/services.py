
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .models import QueueSequence, QueueTicket
from visits.models import Visit
from departments.models import Department


def _get_locked_daily_sequence(business, department, queue_date):
    """
    Get or safely initialize the daily sequence.

    The Department row must already be locked by the caller.
    Recover from missing or outdated sequence records without
    resetting existing ticket numbers.
    """

    maximum = QueueTicket.objects.filter(
        business=business,
        department=department,
        queue_date=queue_date,
    ).aggregate(
        maximum=Max("token_number")
    )["maximum"] or 0

    sequence, _ = QueueSequence.objects.get_or_create(
        business=business,
        department=department,
        queue_date=queue_date,
        defaults={
            "next_number": maximum + 1,
        },
    )

    sequence = QueueSequence.objects.select_for_update().get(
        pk=sequence.pk
    )

    # Never allow the sequence to fall behind existing tickets.
    expected_next = maximum + 1

    if sequence.next_number < expected_next:
        sequence.next_number = expected_next
        sequence.save(update_fields=["next_number"])

    return sequence


@transaction.atomic
def create_queue_ticket(visit):
    """Generate the next daily token safely."""

    visit = Visit.objects.select_for_update().get(
        pk=visit.pk
    )

    department = Department.objects.select_for_update().get(
        pk=visit.department_id,
        business=visit.business,
    )

    if hasattr(visit, "queue_ticket"):
        raise ValueError("This visit already has a queue ticket.")

    if visit.service.department_id != visit.department_id:
        raise ValueError(
            "The selected service does not belong to this department."
        )

    queue_date = timezone.localdate()

    sequence = _get_locked_daily_sequence(
        business=visit.business,
        department=department,
        queue_date=queue_date,
    )

    token_number = sequence.next_number

    sequence.next_number += 1
    sequence.save(update_fields=["next_number"])

    ticket = QueueTicket.objects.create(
        visit=visit,
        business=visit.business,
        department=department,
        queue_date=queue_date,
        token_number=token_number,
    )

    visit.status = Visit.Status.WAITING
    visit.save(update_fields=["status", "updated_at"])

    return ticket


@transaction.atomic
def call_next_customer(business, department, counter=None):
    """
    Call the next waiting customer.

    Each counter can independently manage one active customer.
    """

    today = timezone.localdate()

    # Lock the department to serialize sequence and queue operations.
    department = Department.objects.select_for_update().get(
        pk=department.pk,
        business=business,
    )

    if counter is not None:
        if (
            counter.department_id != department.pk
            or department.business_id != business.pk
        ):
            raise ValueError(
                "This counter does not belong to the selected department."
            )

        if not counter.is_active:
            raise ValueError("This counter is inactive.")

    # Automatically recover if today's sequence is missing.
    _get_locked_daily_sequence(
        business=business,
        department=department,
        queue_date=today,
    )

    active_statuses = [
        QueueTicket.Status.CALLED,
        QueueTicket.Status.ACCEPTED,
        QueueTicket.Status.IN_SERVICE,
    ]

    active_query = QueueTicket.objects.filter(
        business=business,
        department=department,
        queue_date=today,
        status__in=active_statuses,
    )

    if counter is not None:
        active_query = active_query.filter(counter=counter)

    current_ticket = active_query.select_for_update().first()

    if current_ticket:
        if current_ticket.status == QueueTicket.Status.CALLED:
            return current_ticket

        raise ValueError(
            f"Finish the current customer at "
            f"{counter.name if counter else 'this department'} "
            "before calling another customer."
        )

    # Find the next waiting customer.
    ticket = (
        QueueTicket.objects
        .select_for_update()
        .filter(
            business=business,
            department=department,
            queue_date=today,
            status=QueueTicket.Status.WAITING,
        )
        .order_by("token_number")
        .first()
    )

    if ticket is None:
        return None

    ticket.status = QueueTicket.Status.CALLED
    ticket.called_at = timezone.now()
    ticket.counter = counter

    ticket.save(update_fields=[
        "status",
        "called_at",
        "counter",
        "updated_at",
    ])

    return ticket


@transaction.atomic
def accept_customer(ticket_id):
    """Staff confirms that the called customer has arrived."""

    ticket = QueueTicket.objects.select_for_update().get(
        pk=ticket_id
    )

    if ticket.status != QueueTicket.Status.CALLED:
        raise ValueError("Only a called customer can be accepted.")

    ticket.status = QueueTicket.Status.ACCEPTED
    ticket.accepted_at = timezone.now()

    ticket.save(update_fields=[
        "status",
        "accepted_at",
        "updated_at",
    ])

    return ticket


@transaction.atomic
def mark_no_show(ticket_id):
    """Mark a called customer as absent."""

    ticket = QueueTicket.objects.select_for_update().get(
        pk=ticket_id
    )

    if ticket.status != QueueTicket.Status.CALLED:
        raise ValueError("Only a called customer can be marked as no-show.")

    ticket.status = QueueTicket.Status.NO_SHOW

    ticket.save(update_fields=[
        "status",
        "updated_at",
    ])

    return ticket


@transaction.atomic
def start_service(ticket_id):
    """Start service after the customer has been accepted."""

    ticket = (
        QueueTicket.objects
        .select_for_update()
        .select_related("visit")
        .get(pk=ticket_id)
    )

    if ticket.status != QueueTicket.Status.ACCEPTED:
        raise ValueError("Accept the customer before starting service.")

    ticket.status = QueueTicket.Status.IN_SERVICE
    ticket.service_started_at = timezone.now()

    ticket.save(update_fields=[
        "status",
        "service_started_at",
        "updated_at",
    ])

    ticket.visit.status = Visit.Status.IN_PROGRESS
    ticket.visit.save(update_fields=[
        "status",
        "updated_at",
    ])

    return ticket


@transaction.atomic
def complete_service(ticket_id, completed_by):
    """Complete the service and generate its invoice atomically."""

    ticket = (
        QueueTicket.objects
        .select_for_update()
        .select_related("visit")
        .get(pk=ticket_id)
    )

    if ticket.status != QueueTicket.Status.IN_SERVICE:
        raise ValueError("Only an in-service ticket can be completed.")

    now = timezone.now()

    ticket.status = QueueTicket.Status.COMPLETED
    ticket.completed_at = now

    ticket.save(update_fields=[
        "status",
        "completed_at",
        "updated_at",
    ])

    ticket.visit.status = Visit.Status.COMPLETED
    ticket.visit.save(update_fields=[
        "status",
        "updated_at",
    ])

    from billing.services import create_invoice_for_visit

    create_invoice_for_visit(
        ticket.visit,
        completed_by,
    )

    return ticket

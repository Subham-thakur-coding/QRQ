from django.utils import timezone
from .models import QueueTicket


def get_queue_position(ticket):
    """Return the number of waiting customers ahead of this ticket."""

    if ticket.status != QueueTicket.Status.WAITING:
        return 0

    return QueueTicket.objects.filter(
        business=ticket.business,
        department=ticket.department,
        queue_date=timezone.localdate(),
        status=QueueTicket.Status.WAITING,
        token_number__lt=ticket.token_number,
    ).count() + 1
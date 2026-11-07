
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)


def get_queue_group_name(business_id, department_id, queue_date):
    """
    Return the shared channel group name for a business department and date.

    Supports both Python date objects and date strings.
    """
    if hasattr(queue_date, "strftime"):
        date_key = queue_date.strftime("%Y%m%d")
    else:
        date_key = str(queue_date).replace("-", "")

    return f"queue_{business_id}_{department_id}_{date_key}"


def broadcast_queue_update(ticket):
    channel_layer = get_channel_layer()

    if channel_layer is None:
        return

    group_name = get_queue_group_name(
        ticket.business_id,
        ticket.department_id,
        ticket.queue_date,
    )

    try:
        async_to_sync(channel_layer.group_send)(
            group_name,
            {
                "type": "queue.update",
            },
        )
    except Exception:
        logger.exception(
            "Queue broadcast failed for ticket ID %s",
            ticket.pk,
        )

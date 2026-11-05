
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def broadcast_queue_update(ticket):
    channel_layer = get_channel_layer()

    if channel_layer is None:
        return

    group_name = (
        f"queue_{ticket.business_id}_"
        f"{ticket.department_id}_"
        f"{ticket.queue_date:%Y%m%d}"
    )

    async_to_sync(channel_layer.group_send)(
        group_name,
        {
            "type": "queue.update",
        },
    )

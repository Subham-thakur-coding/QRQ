
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from queues.models import QueueTicket
from queues.realtime import broadcast_queue_update


@receiver(post_save, sender=QueueTicket)
def queue_ticket_changed(sender, instance, **kwargs):
    transaction.on_commit(
        lambda: broadcast_queue_update(instance)
    )

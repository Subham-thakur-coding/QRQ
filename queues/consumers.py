
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from queues.models import QueueTicket
from queues.realtime import get_queue_group_name
from queues.snapshots import get_customer_queue_snapshot


class CustomerQueueConsumer(AsyncJsonWebsocketConsumer):

    async def connect(self):
        user = self.scope["user"]

        if not user.is_authenticated:
            await self.close(code=4401)
            return

        self.visit_id = self.scope["url_route"]["kwargs"]["visit_id"]

        ticket_data = await self.get_ticket_access(
            self.visit_id,
            user.pk,
        )

        if not ticket_data:
            await self.close(code=4404)
            return

        self.group_name = get_queue_group_name(
            ticket_data["business_id"],
            ticket_data["department_id"],
            ticket_data["queue_date"],
        )

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )

        await self.accept()

        data = await self.get_queue_data(
            self.visit_id,
            user.pk,
        )

        await self.send_json(data)

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name,
            )

    async def queue_update(self, event):
        data = await self.get_queue_data(
            self.visit_id,
            self.scope["user"].pk,
        )

        if data:
            await self.send_json(data)

    @database_sync_to_async
    def get_ticket_access(self, visit_id, user_id):
        return QueueTicket.objects.filter(
            visit__visit_id=visit_id,
            visit__customer__user_id=user_id,
        ).values(
            "business_id",
            "department_id",
            "queue_date",
        ).first()

    @database_sync_to_async
    def get_queue_data(self, visit_id, user_id):
        return get_customer_queue_snapshot(
            visit_id,
            user_id,
        )

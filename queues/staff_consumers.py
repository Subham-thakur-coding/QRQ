
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from counters.models import Counter
from queues.realtime import get_queue_group_name

class StaffQueueConsumer(AsyncJsonWebsocketConsumer):

    async def connect(self):
        user = self.scope["user"]

        if not user.is_authenticated:
            await self.close(code=4401)
            return

        if getattr(user, "role", None) != "STAFF":
            await self.close(code=4403)
            return

        if not user.is_active:
            await self.close(code=4403)
            return

        counter_id = self.scope["url_route"]["kwargs"]["counter_id"]

        counter_data = await self.get_counter_access(
            counter_id,
            user.pk,
        )

        if not counter_data:
            await self.close(code=4404)
            return

        self.group_name = get_queue_group_name(
            counter_data["business_id"],
            counter_data["department_id"],
            counter_data["queue_date"],
        )

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )

        await self.accept()

        await self.send_json({
            "event": "connected",
            "counter_id": counter_id,
        })

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name,
            )

    async def queue_update(self, event):
        await self.send_json({
            "event": "queue_updated",
        })

    @database_sync_to_async
    def get_counter_access(self, counter_id, user_id):
        from django.utils import timezone

        counter = (
            Counter.objects
            .filter(
                pk=counter_id,
                assigned_staff__id=user_id,
                assigned_staff__is_active=True,
                assigned_staff__staff_profile__is_active_employee=True,
                is_active=True,
                department__is_active=True,
                department__business__is_active=True,
            )
            .values(
                "department__business_id",
                "department_id",
            )
            .first()
        )

        if not counter:
            return None

        return {
            "business_id": counter["department__business_id"],
            "department_id": counter["department_id"],
            "queue_date": timezone.localdate().strftime("%Y%m%d"),
        }

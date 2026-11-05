
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from django.db.models import Q

from queues.models import QueueTicket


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

        self.group_name = (
            f"queue_{ticket_data['business_id']}_"
            f"{ticket_data['department_id']}_"
            f"{ticket_data['queue_date'].replace('-', '')}"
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
        ticket = (
            QueueTicket.objects
            .filter(
                visit__visit_id=visit_id,
                visit__customer__user_id=user_id,
            )
            .first()
        )

        if not ticket:
            return None

        return {
            "business_id": ticket.business_id,
            "department_id": ticket.department_id,
            "queue_date": ticket.queue_date.isoformat(),
        }

    @database_sync_to_async
    def get_queue_data(self, visit_id, user_id):
        ticket = (
            QueueTicket.objects
            .select_related(
                "visit__service",
                "department",
                "counter",
            )
            .filter(
                visit__visit_id=visit_id,
                visit__customer__user_id=user_id,
            )
            .first()
        )

        if not ticket:
            return None

        waiting_tickets = QueueTicket.objects.filter(
            business_id=ticket.business_id,
            department_id=ticket.department_id,
            queue_date=ticket.queue_date,
            status="WAITING",
        )

        position = None

        if ticket.status == "WAITING":
            position = waiting_tickets.filter(
                created_at__lt=ticket.created_at,
            ).count() + 1

        current_ticket = (
            QueueTicket.objects
            .filter(
                business_id=ticket.business_id,
                department_id=ticket.department_id,
                queue_date=ticket.queue_date,
                status__in=["CALLED", "ACCEPTED", "IN_SERVICE"],
            )
            .order_by("called_at", "created_at")
            .first()
        )

        estimated_wait = 0

        if position is not None:
            estimated_wait = max(position - 1, 0) * (
                ticket.visit.service.estimated_duration
            )

        return {
            "token": ticket.display_token,
            "status": ticket.status,
            "status_display": ticket.get_status_display(), # type: ignore
            "department": ticket.department.name,
            "service": ticket.visit.service.name,
            "position": position,
            "waiting_count": waiting_tickets.count(),
            "current_serving": (
                current_ticket.display_token
                if current_ticket else "Not available"
            ),
            "counter": (
                ticket.counter.name
                if ticket.counter else "Not assigned yet"
            ),
            "estimated_wait": estimated_wait,
            "is_completed": ticket.status in [
                "COMPLETED",
                "NO_SHOW",
                "CANCELLED",
            ],
        }

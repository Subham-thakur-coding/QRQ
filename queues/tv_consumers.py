from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from django.utils import timezone

from core.models import Business
from departments.models import Department
from counters.models import Counter
from queues.models import QueueTicket
from queues.realtime import get_queue_group_name

class TVQueueConsumer(AsyncJsonWebsocketConsumer):

    async def connect(self):
        business_slug = self.scope["url_route"]["kwargs"]["business_slug"]
        department_id = self.scope["url_route"]["kwargs"]["department_id"]

        department_data = await self.get_department_access(
            business_slug,
            department_id,
        )

        if not department_data:
            await self.close(code=4404)
            return

        self.business_id = department_data["business_id"]
        self.department_id = department_data["department_id"]
        self.queue_date = department_data["queue_date"]

        self.group_name = get_queue_group_name(
            self.business_id,
            self.department_id,
            self.queue_date,
        )

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )

        await self.accept()

        await self.send_json(
            await self.get_queue_data(
                self.business_id,
                self.department_id,
            )
        )

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name,
            )

    async def queue_update(self, event):
        data = await self.get_queue_data(
            self.business_id,
            self.department_id,
        )

        await self.send_json(data)

    @database_sync_to_async
    def get_department_access(self, business_slug, department_id):

        department = (
            Department.objects
            .filter(
                pk=department_id,
                business__slug=business_slug,
                business__is_active=True,
                is_active=True,
            )
            .values("id", "business_id")
            .first()
        )

        if not department:
            return None

        return {
            "business_id": department["business_id"],
            "department_id": department["id"],
            "queue_date": timezone.localdate().strftime("%Y%m%d"),
        }

    @database_sync_to_async
    def get_queue_data(self, business_id, department_id):

        today = timezone.localdate()

        active_statuses = [
            QueueTicket.Status.CALLED,
            QueueTicket.Status.ACCEPTED,
            QueueTicket.Status.IN_SERVICE,
        ]

        counters = list(
            Counter.objects.filter(
                department_id=department_id,
                is_active=True,
                department__business_id=business_id,
            ).order_by("name")
        )

        current_tickets = (
            QueueTicket.objects
            .filter(
                business_id=business_id,
                department_id=department_id,
                queue_date=today,
                status__in=active_statuses,
            )
            .select_related("counter")
            .order_by("-called_at", "-created_at")
        )

        current_by_counter = {}

        for ticket in current_tickets:
            if ticket.counter_id and ticket.counter_id not in current_by_counter:
                current_by_counter[ticket.counter_id] = ticket

        counter_data = []

        for counter in counters:
            ticket = current_by_counter.get(counter.id)

            counter_data.append({
                "name": counter.name,
                "token": ticket.display_token if ticket else None,
                "status": ticket.get_status_display() if ticket else None,
            })

        recently_called = (
            QueueTicket.objects
            .filter(
                business_id=business_id,
                department_id=department_id,
                queue_date=today,
                status__in=active_statuses,
                called_at__isnull=False,
            )
            .select_related("counter")
            .order_by("-called_at")[:6]
        )

        waiting_count = QueueTicket.objects.filter(
            business_id=business_id,
            department_id=department_id,
            queue_date=today,
            status=QueueTicket.Status.WAITING,
        ).count()

        return {
            "event": "queue_updated",
            "waiting_count": waiting_count,
            "counters": counter_data,
            "recently_called": [
                {
                    "token": ticket.display_token,
                    "counter": (
                        ticket.counter.name
                        if ticket.counter else "Counter"
                    ),
                }
                for ticket in recently_called
            ],
            "updated_at": timezone.localtime().strftime("%I:%M:%S %p"),
        }


class HospitalTVQueueConsumer(AsyncJsonWebsocketConsumer):

    async def connect(self):
        business_slug = self.scope["url_route"]["kwargs"]["business_slug"]

        access_data = await self.get_hospital_access(business_slug)

        if not access_data:
            await self.close(code=4404)
            return

        self.business_id = access_data["business_id"]
        self.department_ids = access_data["department_ids"]
        self.queue_date = access_data["queue_date"]

        self.group_names = [
            get_queue_group_name(
                self.business_id,
                department_id,
                self.queue_date,
            )
            for department_id in self.department_ids
        ]

        for group_name in self.group_names:
            await self.channel_layer.group_add(
                group_name,
                self.channel_name,
            )

        await self.accept()

        await self.send_json(
            await self.get_hospital_queue_data(
                self.business_id,
                self.department_ids,
            )
        )

    async def disconnect(self, close_code):
        for group_name in getattr(self, "group_names", []):
            await self.channel_layer.group_discard(
                group_name,
                self.channel_name,
            )

    async def queue_update(self, event):
        data = await self.get_hospital_queue_data(
            self.business_id,
            self.department_ids,
        )

        await self.send_json(data)

    @database_sync_to_async
    def get_hospital_access(self, business_slug):
        business = Business.objects.filter(
            slug=business_slug,
            is_active=True,
        ).first()

        if not business:
            return None

        departments = list(
            Department.objects.filter(
                business=business,
                is_active=True,
            ).values_list("id", flat=True)
        )

        return {
            "business_id": business.id,
            "department_ids": departments,
            "queue_date": timezone.localdate().strftime("%Y%m%d"),
        }

    @database_sync_to_async
    def get_hospital_queue_data(self, business_id, department_ids):
        from django.db.models import Count, Q

        today = timezone.localdate()

        active_statuses = [
            QueueTicket.Status.CALLED,
            QueueTicket.Status.ACCEPTED,
            QueueTicket.Status.IN_SERVICE,
        ]

        departments = Department.objects.filter(
            business_id=business_id,
            id__in=department_ids,
            is_active=True,
        ).order_by("name")

        counters = Counter.objects.filter(
            department__business_id=business_id,
            department_id__in=department_ids,
            is_active=True,
        ).order_by("name")

        current_tickets = (
            QueueTicket.objects.filter(
                business_id=business_id,
                department_id__in=department_ids,
                queue_date=today,
                status__in=active_statuses,
                counter__isnull=False,
            )
            .select_related("counter")
            .order_by("-called_at", "-created_at")
        )

        current_by_counter = {}

        for ticket in current_tickets:
            if ticket.counter_id not in current_by_counter:
                current_by_counter[ticket.counter_id] = ticket

        waiting_counts = {
            item["department_id"]: item["total"]
            for item in QueueTicket.objects.filter(
                business_id=business_id,
                department_id__in=department_ids,
                queue_date=today,
                status=QueueTicket.Status.WAITING,
            )
            .values("department_id")
            .annotate(total=Count("id"))
        }

        counters_by_department = {}

        for counter in counters:
            ticket = current_by_counter.get(counter.id)

            counters_by_department.setdefault(
                counter.department_id,
                [],
            ).append({
                "id": counter.id,
                "name": counter.name,
                "code": counter.code,
                "token": ticket.display_token if ticket else None,
                "status": ticket.get_status_display() if ticket else None,
            })

        department_data = []

        for department in departments:
            department_counters = counters_by_department.get(
                department.id,
                [],
            )

            department_data.append({
                "id": department.id,
                "name": department.name,
                "code": department.code,
                "waiting_count": waiting_counts.get(department.id, 0),
                "active_counters": len(department_counters),
                "counters": department_counters,
            })

        return {
            "event": "hospital_queue_updated",
            "departments": department_data,
            "updated_at": timezone.localtime().strftime("%I:%M:%S %p"),
        }

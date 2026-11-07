from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from counters.models import Counter
from departments.models import Department
from queues.models import QueueTicket

def get_customer_queue_snapshot(visit_id, user_id):
    """
    Return the live queue snapshot for a customer's own visit.

    Preserve the existing customer WebSocket response structure
    and queue-position calculation.
    """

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
        status=QueueTicket.Status.WAITING,
    )

    position = None

    if ticket.status == QueueTicket.Status.WAITING:
        position = waiting_tickets.filter(
            created_at__lt=ticket.created_at,
        ).count() + 1

    current_ticket = (
        QueueTicket.objects
        .filter(
            business_id=ticket.business_id,
            department_id=ticket.department_id,
            queue_date=ticket.queue_date,
            status__in=[
                QueueTicket.Status.CALLED,
                QueueTicket.Status.ACCEPTED,
                QueueTicket.Status.IN_SERVICE,
            ],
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
        "status_display": ticket.get_status_display(),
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
            QueueTicket.Status.COMPLETED,
            QueueTicket.Status.NO_SHOW,
            QueueTicket.Status.CANCELLED,
        ],
    }

def get_tv_queue_snapshot(business_id, department_id):
    """Return the live queue snapshot for one department TV."""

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
        if (
            ticket.counter_id
            and ticket.counter_id not in current_by_counter
        ):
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

def get_hospital_queue_snapshot(business_id, department_ids):
    """Return the live queue snapshot for a hospital TV."""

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
        QueueTicket.objects
        .filter(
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
        for item in (
            QueueTicket.objects
            .filter(
                business_id=business_id,
                department_id__in=department_ids,
                queue_date=today,
                status=QueueTicket.Status.WAITING,
            )
            .values("department_id")
            .annotate(total=Count("id"))
        )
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
            "status": (
                ticket.get_status_display()
                if ticket else None
            ),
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


def get_staff_queue_snapshot(user):
    """
    Return the live queue snapshot for an authenticated staff user.

    Only active counters assigned to an active staff employee
    are included. Existing dashboard statistics and ordering
    are preserved.
    """

    today = timezone.localdate()

    counters = list(
        Counter.objects.filter(
            assigned_staff=user,
            assigned_staff__is_active=True,
            assigned_staff__staff_profile__is_active_employee=True,
            is_active=True,
            department__is_active=True,
            department__business__is_active=True,
        )
        .select_related(
            "department",
            "department__business",
        )
        .order_by("department__name", "name")
    )

    department_ids = {
        counter.department_id for counter in counters
    }

    department_tickets = QueueTicket.objects.filter(
        department_id__in=department_ids,
        queue_date=today,
    )

    assigned_active_tickets = QueueTicket.objects.filter(
        counter__in=counters,
        queue_date=today,
    )

    stats = {
        "waiting": department_tickets.filter(
            status=QueueTicket.Status.WAITING,
        ).count(),

        "called": assigned_active_tickets.filter(
            status=QueueTicket.Status.CALLED,
        ).count(),

        "accepted": assigned_active_tickets.filter(
            status=QueueTicket.Status.ACCEPTED,
        ).count(),

        "in_service": assigned_active_tickets.filter(
            status=QueueTicket.Status.IN_SERVICE,
        ).count(),

        "completed": department_tickets.filter(
            status=QueueTicket.Status.COMPLETED,
        ).count(),

        "no_show": department_tickets.filter(
            status=QueueTicket.Status.NO_SHOW,
        ).count(),
    }

    active_statuses = [
        QueueTicket.Status.CALLED,
        QueueTicket.Status.ACCEPTED,
        QueueTicket.Status.IN_SERVICE,
    ]

    def serialize_ticket(ticket):
        return {
            "id": ticket.pk,
            "token": ticket.display_token,
            "status": ticket.status,
            "status_display": ticket.get_status_display(),
            "service": ticket.visit.service.name,
            "visit_id": str(ticket.visit.visit_id),
            "document_url": reverse(
                "documents:staff_upload",
                args=[ticket.visit.visit_id],
            ),
        }

    counter_rows = []

    for counter in counters:

        active_tickets = (
            QueueTicket.objects
            .filter(
                counter=counter,
                queue_date=today,
                status__in=active_statuses,
            )
            .select_related(
                "visit__service",
                "department",
            )
            .order_by("created_at")
        )

        waiting_count = QueueTicket.objects.filter(
            business_id=counter.department.business_id,
            department=counter.department,
            queue_date=today,
            status=QueueTicket.Status.WAITING,
        ).count()

        recent_completed_tickets = (
            QueueTicket.objects
            .filter(
                counter=counter,
                queue_date=today,
                status=QueueTicket.Status.COMPLETED,
            )
            .select_related(
                "visit__service",
                "department",
            )
            .order_by("-completed_at")[:10]
        )

        counter_rows.append({
            "counter_id": counter.pk,
            "counter_name": counter.name,
            "counter_code": counter.code,
            "department_name": counter.department.name,
            "business_name": counter.department.business.name,
            "waiting_count": waiting_count,
            "active_count": active_tickets.count(),
            "active_tickets": [
                serialize_ticket(ticket)
                for ticket in active_tickets
            ],
            "recent_completed_tickets": [
                serialize_ticket(ticket)
                for ticket in recent_completed_tickets
            ],
        })

    return {
        "date": today.isoformat(),
        "stats": stats,
        "counter_count": len(counter_rows),
        "counter_rows": counter_rows,
    }

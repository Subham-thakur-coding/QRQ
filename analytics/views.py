
from datetime import datetime
from statistics import mean

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone

from accounts.decorators import role_required
from core.models import BusinessMembership
from departments.models import Department
from counters.models import Counter
from visits.models import Visit
from queues.models import QueueTicket
from billing.models import Invoice
from escalations.models import Escalation


def calculate_average_minutes(queryset, start_field, end_field):
    """Calculate average duration between two timestamp fields."""
    durations = []

    for end_time, start_time in queryset.values_list(
        end_field,
        start_field,
    ):
        if end_time and start_time:
            duration = (end_time - start_time).total_seconds()

            if duration >= 0:
                durations.append(duration / 60)

    return round(mean(durations), 1) if durations else 0


@login_required
@role_required("ADMIN", "OWNER")
def dashboard(request):

    # 1. Accessible businesses
    businesses = (
        BusinessMembership.objects
        .filter(
            user=request.user,
            role=request.user.role,
            is_active=True,
            business__is_active=True,
        )
        .select_related("business")
        .values_list("business_id", "business__name")
    )

    business_choices = list(businesses)

    if not business_choices:
        return render(
            request,
            "analytics/dashboard.html",
            {
                "business": None,
                "business_choices": [],
                "no_business_access": True,
            },
        )

    allowed_business_ids = [
        business_id for business_id, business_name in business_choices
    ]

    # 2. Select business
    selected_business_id = request.GET.get("business", "").strip()

    try:
        selected_business_id = int(selected_business_id)
    except (TypeError, ValueError):
        selected_business_id = allowed_business_ids[0]

    if selected_business_id not in allowed_business_ids:
        selected_business_id = allowed_business_ids[0]

    business = (
        BusinessMembership.objects
        .select_related("business")
        .get(
            user=request.user,
            role=request.user.role,
            is_active=True,
            business_id=selected_business_id,
            business__is_active=True,
        )
        .business
    )

    # 3. Date filters
    today = timezone.localdate()

    def parse_date(value, fallback):
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return fallback

    start_date = parse_date(
        request.GET.get("start_date"),
        today.replace(day=1),
    )

    end_date = parse_date(
        request.GET.get("end_date"),
        today,
    )

    if start_date > end_date:
        start_date, end_date = end_date, start_date

    # 4. Business-scoped querysets
    visits = Visit.objects.filter(
        business=business,
        created_at__date__range=(start_date, end_date),
    )

    tickets = QueueTicket.objects.filter(
        business=business,
        queue_date__range=(start_date, end_date),
    )

    invoices = Invoice.objects.filter(
        business=business,
        created_at__date__range=(start_date, end_date),
    )

    escalations = Escalation.objects.filter(
        business=business,
        created_at__date__range=(start_date, end_date),
    )

    # 5. Visit and queue metrics
    total_visits = visits.count()

    completed_visits = visits.filter(
        status=Visit.Status.COMPLETED
    ).count()

    waiting_tickets = tickets.filter(
        status=QueueTicket.Status.WAITING
    ).count()

    no_show_tickets = tickets.filter(
        status=QueueTicket.Status.NO_SHOW
    ).count()

    cancelled_visits = visits.filter(
        status=Visit.Status.CANCELLED
    ).count()

    # 6. Average durations
    average_wait_minutes = calculate_average_minutes(
        tickets.filter(called_at__isnull=False),
        "created_at",
        "called_at",
    )

    average_service_minutes = calculate_average_minutes(
        tickets.filter(
            completed_at__isnull=False,
            service_started_at__isnull=False,
        ),
        "service_started_at",
        "completed_at",
    )

    # 7. Billing metrics
    approved_invoices = invoices.filter(
        payment_status="APPROVED"
    )

    pending_invoices = invoices.filter(
        payment_status="PENDING"
    )

    rejected_invoices = invoices.filter(
        payment_status="REJECTED"
    )

    approved_revenue = (
        approved_invoices.aggregate(
            total=Sum("amount")
        )["total"] or 0
    )

    approved_payment_count = approved_invoices.count()
    pending_payment_count = pending_invoices.count()
    rejected_payment_count = rejected_invoices.count()

    # 8. Escalation metrics
    escalation_counts = {
        "total": escalations.count(),
        "open": escalations.filter(
            status=Escalation.Status.OPEN
        ).count(),
        "in_review": escalations.filter(
            status=Escalation.Status.IN_REVIEW
        ).count(),
        "resolved": escalations.filter(
            status=Escalation.Status.RESOLVED
        ).count(),
        "rejected": escalations.filter(
            status=Escalation.Status.REJECTED
        ).count(),
    }

    # 9. Department performance
    department_rows = []

    departments = Department.objects.filter(
        business=business,
        is_active=True,
    ).order_by("name")

    for department in departments:

        department_visits = visits.filter(
            department=department
        )

        department_tickets = tickets.filter(
            department=department
        )

        department_rows.append({
            "department": department,
            "total_visits": department_visits.count(),
            "completed_visits": department_visits.filter(
                status=Visit.Status.COMPLETED
            ).count(),
            "waiting_tickets": department_tickets.filter(
                status=QueueTicket.Status.WAITING
            ).count(),
            "no_show_tickets": department_tickets.filter(
                status=QueueTicket.Status.NO_SHOW
            ).count(),
        })

    # 10. Counter workload
    counter_rows = []

    counters = Counter.objects.filter(
        department__business=business,
        department__is_active=True,
        is_active=True,
    ).select_related(
        "department"
    ).order_by(
        "department__name",
        "name",
    )

    for counter in counters:

        counter_tickets = tickets.filter(
            counter=counter
        )

        counter_rows.append({
            "counter": counter,
            "total_tickets": counter_tickets.count(),
            "completed_tickets": counter_tickets.filter(
                status=QueueTicket.Status.COMPLETED
            ).count(),
            "no_show_tickets": counter_tickets.filter(
                status=QueueTicket.Status.NO_SHOW
            ).count(),
            "waiting_tickets": counter_tickets.filter(
                status=QueueTicket.Status.WAITING
            ).count(),
        })

    # 11. Daily visit chart data
    daily_visit_rows = list(
        visits.annotate(
            day=TruncDate("created_at")
        )
        .values("day")
        .annotate(
            total=Count("id"),
            completed=Count(
                "id",
                filter=Q(status=Visit.Status.COMPLETED),
            ),
        )
        .order_by("day")
    )

    daily_visit_chart = {
        "labels": [
            row["day"].strftime("%d %b")
            for row in daily_visit_rows
        ],
        "total": [
            row["total"]
            for row in daily_visit_rows
        ],
        "completed": [
            row["completed"]
            for row in daily_visit_rows
        ],
    }

    # 12. Department chart data
    department_chart = {
        "labels": [
            row["department"].name
            for row in department_rows
        ],
        "total": [
            row["total_visits"]
            for row in department_rows
        ],
        "completed": [
            row["completed_visits"]
            for row in department_rows
        ],
        "waiting": [
            row["waiting_tickets"]
            for row in department_rows
        ],
        "no_show": [
            row["no_show_tickets"]
            for row in department_rows
        ],
    }

    # 13. Counter chart data
    counter_chart = {
        "labels": [
            row["counter"].name
            for row in counter_rows
        ],
        "total": [
            row["total_tickets"]
            for row in counter_rows
        ],
        "completed": [
            row["completed_tickets"]
            for row in counter_rows
        ],
        "waiting": [
            row["waiting_tickets"]
            for row in counter_rows
        ],
        "no_show": [
            row["no_show_tickets"]
            for row in counter_rows
        ],
    }

    # 14. Financial and escalation chart data
    payment_chart = {
        "labels": ["Approved", "Pending", "Rejected"],
        "counts": [
            approved_payment_count,
            pending_payment_count,
            rejected_payment_count,
        ],
        "approved_revenue": float(approved_revenue),
    }

    escalation_chart = {
        "labels": ["Open", "In Review", "Resolved", "Rejected"],
        "counts": [
            escalation_counts["open"],
            escalation_counts["in_review"],
            escalation_counts["resolved"],
            escalation_counts["rejected"],
        ],
    }

    # 15. Render dashboard
    context = {
        "business": business,
        "business_choices": business_choices,

        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),

        "total_visits": total_visits,
        "completed_visits": completed_visits,
        "waiting_tickets": waiting_tickets,
        "no_show_tickets": no_show_tickets,
        "cancelled_visits": cancelled_visits,

        "average_wait_minutes": average_wait_minutes,
        "average_service_minutes": average_service_minutes,

        "approved_revenue": approved_revenue,
        "approved_payment_count": approved_payment_count,
        "pending_payment_count": pending_payment_count,
        "rejected_payment_count": rejected_payment_count,

        "escalation_counts": escalation_counts,

        "department_rows": department_rows,
        "counter_rows": counter_rows,

        "daily_visit_chart": daily_visit_chart,
        "department_chart": department_chart,
        "counter_chart": counter_chart,
        "payment_chart": payment_chart,
        "escalation_chart": escalation_chart,
    }

    return render(
        request,
        "analytics/dashboard.html",
        context,
    )

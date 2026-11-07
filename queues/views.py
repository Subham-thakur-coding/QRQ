
from core.models import Business
from departments.models import Department

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.http import JsonResponse


from accounts.decorators import role_required
from counters.models import Counter
from queues.models import QueueTicket
from queues.services import (
    call_next_customer,
    accept_customer,
    mark_no_show,
    start_service,
    complete_service,
)
from queues.snapshots import (
    get_staff_queue_snapshot,
    get_tv_queue_snapshot,
    get_hospital_queue_snapshot,
)

@role_required("STAFF")
def staff_queue(request):

    today = timezone.localdate()

    # Only active employees assigned to active counters.
    counters = list(
        Counter.objects.filter(
            assigned_staff=request.user,
            assigned_staff__is_active=True,
            assigned_staff__staff_profile__is_active_employee=True,
            is_active=True,
            department__is_active=True,
            department__business__is_active=True,
        ).select_related(
            "department",
            "department__business",
        ).order_by("department__name", "name")
    )

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "call_next":
            counter = get_object_or_404(
                Counter.objects.filter(
                    assigned_staff=request.user,
                    assigned_staff__is_active=True,
                    assigned_staff__staff_profile__is_active_employee=True,
                    is_active=True,
                    department__is_active=True,
                    department__business__is_active=True,
                ),
                pk=request.POST.get("counter_id"),
            )

            try:
                ticket = call_next_customer(
                    business=counter.department.business,
                    department=counter.department,
                    counter=counter,
                )

                if ticket:
                    messages.success(
                        request,
                        f"Token {ticket.display_token} has been called.",
                    )
                else:
                    messages.info(
                        request,
                        "No waiting customers right now.",
                    )

            except ValueError as error:
                messages.error(request, str(error))

        else:
            ticket = get_object_or_404(
                QueueTicket.objects.filter(
                    counter__assigned_staff=request.user,
                    counter__assigned_staff__is_active=True,
                    counter__assigned_staff__staff_profile__is_active_employee=True,
                    counter__is_active=True,
                    counter__department__is_active=True,
                    counter__department__business__is_active=True,
                ),
                pk=request.POST.get("ticket_id"),
            )

            actions = {
                "accept": (accept_customer, "Customer accepted."),
                "no_show": (mark_no_show, "Customer marked as no-show."),
                "start": (start_service, "Service started."),
                "complete": (complete_service, "Service completed."),
            }

            if action in actions:
                service_function, success_message = actions[action]

                try:
                    if action == "complete":
                        service_function(ticket.pk, request.user)
                    else:
                        service_function(ticket.pk)

                    messages.success(request, success_message)

                except ValueError as error:
                    messages.error(request, str(error))

            else:
                messages.error(request, "Invalid queue action.")

        return redirect("queues:staff_queue")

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

    # Dashboard statistics.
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

    counter_rows = []

    active_statuses = [
        QueueTicket.Status.CALLED,
        QueueTicket.Status.ACCEPTED,
        QueueTicket.Status.IN_SERVICE,
    ]

    for counter in counters:

        # Currently active tickets for this counter.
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

        # Waiting customers in this department.
        waiting_count = QueueTicket.objects.filter(
            business_id=counter.department.business_id,
            department=counter.department,
            queue_date=today,
            status=QueueTicket.Status.WAITING,
        ).count()

        # Last 10 completed visits handled by this counter today.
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
            "counter": counter,
            "active_tickets": active_tickets,
            "waiting_count": waiting_count,
            "recent_completed_tickets": recent_completed_tickets,
        })

    return render(
        request,
        "queues/staff_queue.html",
        {
            "counter_rows": counter_rows,
            "stats": stats,
            "today": today,
        },
    )

@role_required("STAFF")
def staff_queue_snapshot(request):
    snapshot = get_staff_queue_snapshot(request.user)

    return JsonResponse(snapshot)

def tv_display(request, business_slug, department_id):
    business = get_object_or_404(
        Business,
        slug=business_slug,
        is_active=True,
    )

    department = get_object_or_404(
        Department,
        pk=department_id,
        business=business,
        is_active=True,
    )

    return render(
        request,
        "queues/tv_display.html",
        {
            "business": business,
            "department": department,
        },
    )

def tv_snapshot(request, business_slug, department_id):
    business = get_object_or_404(
        Business,
        slug=business_slug,
        is_active=True,
    )

    department = get_object_or_404(
        Department,
        pk=department_id,
        business=business,
        is_active=True,
    )

    snapshot = get_tv_queue_snapshot(
        business.pk,
        department.pk,
    )

    return JsonResponse(snapshot)

def tv_hospital_display(request, business_slug):
    business = get_object_or_404(
        Business,
        slug=business_slug,
        is_active=True,
    )

    departments = Department.objects.filter(
        business=business,
        is_active=True,
    ).order_by("name")

    return render(
        request,
        "queues/tv_hospital_display.html",
        {
            "business": business,
            "departments": departments,
        },
    )

def tv_hospital_snapshot(request, business_slug):
    business = get_object_or_404(
        Business,
        slug=business_slug,
        is_active=True,
    )

    departments = Department.objects.filter(
        business=business,
        is_active=True,
    ).order_by("name")

    snapshot = get_hospital_queue_snapshot(
        business.pk,
        list(departments.values_list("id", flat=True)),
    )

    return JsonResponse(snapshot)
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from core.models import BusinessMembership
from counters.forms import CounterForm
from counters.models import Counter


# =========================================================
# BUSINESS ACCESS
# =========================================================

def get_counter_business(request):
    """
    Return a business the logged-in user can access
    through an active business membership.
    """

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    requested_id = (
        request.POST.get("business_id")
        or request.GET.get("business")
    )

    if requested_id:
        try:
            requested_id = int(requested_id)
        except (TypeError, ValueError):
            return None

        membership = memberships.filter(
            business_id=requested_id
        ).first()

        return membership.business if membership else None

    membership = memberships.first()

    return membership.business if membership else None


def counter_list_redirect(business):
    url = reverse("counters:counter_list")

    if business:
        return redirect(f"{url}?business={business.pk}")

    return redirect(url)


# =========================================================
# COUNTER MANAGEMENT
# =========================================================

@login_required
@role_required("HR", "ADMIN", "OWNER")
def counter_list(request):

    business = get_counter_business(request)

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    counters = Counter.objects.none()

    if business:
        counters = Counter.objects.filter(
            department__business=business,
        ).select_related(
            "department",
            "department__business",
        ).prefetch_related(
            "assigned_staff",
        ).annotate(
            assigned_staff_count=Count("assigned_staff", distinct=True)
        )

    context = {
        "business": business,
        "businesses": memberships,
        "counters": counters,
        "can_manage": request.user.role in ["ADMIN", "OWNER"],
        "active_page": "counters",
    }

    return render(
        request,
        "counters/counter_list.html",
        context,
    )


@login_required
@role_required("ADMIN", "OWNER")
def counter_create(request):

    business = get_counter_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return counter_list_redirect(None)

    if request.method == "POST":
        form = CounterForm(
            request.POST,
            business=business,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Counter created successfully.",
            )

            return counter_list_redirect(business)

    else:
        form = CounterForm(business=business)

    return render(
        request,
        "counters/counter_form.html",
        {
            "form": form,
            "business": business,
            "page_title": "Create Counter",
        },
    )


@login_required
@role_required("ADMIN", "OWNER")
def counter_edit(request, counter_id):

    business = get_counter_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return counter_list_redirect(None)

    counter = get_object_or_404(
        Counter,
        pk=counter_id,
        department__business=business,
    )

    if request.method == "POST":
        form = CounterForm(
            request.POST,
            instance=counter,
            business=business,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Counter updated successfully.",
            )

            return counter_list_redirect(business)

    else:
        form = CounterForm(
            instance=counter,
            business=business,
        )

    return render(
        request,
        "counters/counter_form.html",
        {
            "form": form,
            "business": business,
            "counter": counter,
            "page_title": "Edit Counter",
        },
    )


@login_required
@require_POST
@role_required("ADMIN", "OWNER")
def counter_toggle_status(request, counter_id):

    business = get_counter_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return counter_list_redirect(None)

    counter = get_object_or_404(
        Counter,
        pk=counter_id,
        department__business=business,
    )

    counter.is_active = not counter.is_active

    counter.save(update_fields=["is_active"])

    status = "activated" if counter.is_active else "deactivated"

    messages.success(
        request,
        f"Counter {status} successfully.",
    )

    return counter_list_redirect(business)

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.contrib.auth import get_user_model

from accounts.decorators import role_required
from counters.models import Counter
from customers.models import CustomerProfile
from core.models import BusinessMembership

from .forms import EscalationForm
from .models import Escalation, EscalationAudit


# =====================================================
# CUSTOMER VIEWS
# =====================================================

@login_required
@role_required("CUSTOMER")
def create_escalation(request):
    customer = get_object_or_404(
        CustomerProfile,
        user=request.user,
    )

    if request.method == "POST":
        form = EscalationForm(request.POST, user=request.user)

        if form.is_valid():
            escalation = form.save(commit=False)
            escalation.customer = customer
            escalation.priority = Escalation.Priority.MEDIUM
            escalation.status = Escalation.Status.OPEN
            escalation.save()

            messages.success(
                request,
                f"Your complaint has been submitted. "
                f"Tracking ID: {escalation.tracking_id}",
            )

            return redirect(
                "escalations:customer_detail",
                tracking_id=escalation.tracking_id,
            )

    else:
        form = EscalationForm(user=request.user)

    return render(
        request,
        "escalations/create_escalation.html",
        {"form": form},
    )


@login_required
@role_required("CUSTOMER")
def customer_escalations(request):
    escalations = (
        Escalation.objects
        .filter(customer__user=request.user)
        .select_related("business", "visit", "assigned_to")
        .order_by("-created_at")
    )

    return render(
        request,
        "escalations/customer_escalations.html",
        {"escalations": escalations},
    )


@login_required
@role_required("CUSTOMER")
def customer_escalation_detail(request, tracking_id):
    escalation = get_object_or_404(
        Escalation.objects.select_related(
            "business",
            "visit",
            "customer",
            "assigned_to",
        ),
        tracking_id=tracking_id,
        customer__user=request.user,
    )

    return render(
        request,
        "escalations/customer_escalation_detail.html",
        {"escalation": escalation},
    )


# =====================================================
# STAFF HELPER
# =====================================================

def get_staff_business_ids(user):
    return (
        Counter.objects
        .filter(
            assigned_staff=user,
            assigned_staff__role="STAFF",
            assigned_staff__is_active=True,
            assigned_staff__staff_profile__is_active_employee=True,
            is_active=True,
            department__is_active=True,
            department__business__is_active=True,
        )
        .values_list("department__business_id", flat=True)
        .distinct()
    )

# =====================================================
# ADMIN / OWNER ESCALATION MANAGEMENT
# =====================================================

@login_required
@role_required("ADMIN", "OWNER")
def management_escalations(request):

    # Only access businesses where the user has an
    # active membership matching their account role.
    business_ids = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).values_list("business_id", flat=True)

    escalations = (
        Escalation.objects
        .filter(business_id__in=business_ids)
        .select_related(
            "business",
            "customer__user",
            "visit",
            "assigned_to",
        )
        .order_by("-created_at")
    )

    # Dashboard filters
    status = request.GET.get("status", "")
    priority = request.GET.get("priority", "")
    category = request.GET.get("category", "")
    assigned = request.GET.get("assigned", "")

    if status in Escalation.Status.values:
        escalations = escalations.filter(status=status)

    if priority in Escalation.Priority.values:
        escalations = escalations.filter(priority=priority)

    if category in Escalation.Category.values:
        escalations = escalations.filter(category=category)

    if assigned == "yes":
        escalations = escalations.filter(
            assigned_to__isnull=False
        )

    elif assigned == "no":
        escalations = escalations.filter(
            assigned_to__isnull=True
        )

    # Summary counts across all accessible businesses.
    summary = Escalation.objects.filter(
        business_id__in=business_ids
    )

    context = {
        "escalations": escalations,
        "total_complaints": summary.count(),
        "open_complaints": summary.filter(
            status=Escalation.Status.OPEN
        ).count(),
        "in_review_complaints": summary.filter(
            status=Escalation.Status.IN_REVIEW
        ).count(),
        "unassigned_complaints": summary.filter(
            assigned_to__isnull=True
        ).count(),

        "selected_status": status,
        "selected_priority": priority,
        "selected_category": category,
        "selected_assigned": assigned,

        "statuses": Escalation.Status.choices,
        "priorities": Escalation.Priority.choices,
        "categories": Escalation.Category.choices,
    }

    return render(
        request,
        "escalations/management_escalations.html",
        context,
    )

# =====================================================
# ADMIN / OWNER ESCALATION DETAILS
# =====================================================


@login_required
@role_required("ADMIN", "OWNER")
def management_escalation_detail(request, tracking_id):

    # Get businesses managed by the logged-in Admin or Owner.
    business_ids = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).values_list("business_id", flat=True)

    # Fetch the escalation only if it belongs to a managed business.
    escalation = get_object_or_404(
        Escalation.objects.select_related(
            "business",
            "customer__user",
            "visit__service",
            "visit__department",
            "assigned_to",
        ).prefetch_related(
            "audit_logs__actor",
            "audit_logs__previous_assigned_to",
            "audit_logs__new_assigned_to",
        ),
        tracking_id=tracking_id,
        business_id__in=business_ids,
    )

    # Only active staff assigned to an active counter
    # in this business are eligible for assignment.
    eligible_staff = (
        Counter.objects.filter(
            department__business_id=escalation.business_id,
            department__is_active=True,
            department__business__is_active=True,
            is_active=True,
            assigned_staff__role="STAFF",
            assigned_staff__is_active=True,
            assigned_staff__staff_profile__is_active_employee=True,
        )
        .values(
            "assigned_staff",
            "assigned_staff__username",
        )
        .distinct()
        .order_by("assigned_staff__username")
    )

    return render(
        request,
        "escalations/management_escalation_detail.html",
        {
            "escalation": escalation,
            "eligible_staff": eligible_staff,
            "audit_logs": escalation.audit_logs.all(),
            "priorities": Escalation.Priority.choices,
        },
    )


@login_required
@role_required("ADMIN", "OWNER")
@require_POST
def manage_escalation(request, tracking_id):

    User = get_user_model()

    # Get businesses managed by the logged-in user.
    business_ids = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).values_list("business_id", flat=True)

    action = request.POST.get("action", "").strip()

    with transaction.atomic():

        # Lock the escalation before making changes.
        escalation = get_object_or_404(
            Escalation.objects.select_for_update(),
            tracking_id=tracking_id,
            business_id__in=business_ids,
        )

        # Only active complaints can be managed.
        if escalation.status not in [
            Escalation.Status.OPEN,
            Escalation.Status.IN_REVIEW,
        ]:
            messages.error(
                request,
                "This complaint can no longer be modified.",
            )
            return redirect(
                "escalations:management_detail",
                tracking_id=tracking_id,
            )

        # -----------------------------------------
        # ASSIGN OR REASSIGN STAFF
        # -----------------------------------------
        if action == "assign_staff":

            staff_id = request.POST.get("staff_id", "").strip()

            if not staff_id:
                messages.error(
                    request,
                    "Please select a staff member.",
                )

            else:

                staff = User.objects.filter(
                    pk=staff_id,
                    role="STAFF",
                    is_active=True,
                    staff_profile__is_active_employee=True,
                ).first()

                if not staff:
                    messages.error(
                        request,
                        "The selected staff account is invalid or inactive.",
                    )

                else:

                    # Verify that the staff member is assigned
                    # to an active counter in this business.
                    eligible = Counter.objects.filter(
                        department__business_id=escalation.business_id,
                        department__is_active=True,
                        department__business__is_active=True,
                        is_active=True,
                        assigned_staff=staff,
                    ).exists()

                    if not eligible:
                        messages.error(
                            request,
                            "This staff member is not eligible for this business.",
                        )

                    elif escalation.assigned_to_id == staff.id:
                        messages.info(
                            request,
                            "This complaint is already assigned to that staff member.",
                        )

                    else:

                        previous_staff = escalation.assigned_to

                        if previous_staff is None:
                            audit_action = (
                                EscalationAudit.Action.STAFF_ASSIGNED
                            )
                        else:
                            audit_action = (
                                EscalationAudit.Action.STAFF_REASSIGNED
                            )

                        escalation.assigned_to = staff
                        escalation.save(
                            update_fields=["assigned_to", "updated_at"]
                        )

                        EscalationAudit.objects.create(
                            escalation=escalation,
                            actor=request.user,
                            action=audit_action,
                            previous_assigned_to=previous_staff,
                            new_assigned_to=staff,
                        )

                        messages.success(
                            request,
                            f"Complaint successfully assigned to {staff.username}.",
                        )

        # -----------------------------------------
        # UNASSIGN STAFF
        # -----------------------------------------
        elif action == "unassign_staff":

            previous_staff = escalation.assigned_to

            if previous_staff is None:
                messages.info(
                    request,
                    "This complaint is already unassigned.",
                )

            else:

                escalation.assigned_to = None
                escalation.save(
                    update_fields=["assigned_to", "updated_at"]
                )

                EscalationAudit.objects.create(
                    escalation=escalation,
                    actor=request.user,
                    action=EscalationAudit.Action.STAFF_UNASSIGNED,
                    previous_assigned_to=previous_staff,
                    new_assigned_to=None,
                )

                messages.success(
                    request,
                    "Staff member successfully unassigned.",
                )

        # -----------------------------------------
        # CHANGE PRIORITY
        # -----------------------------------------
        elif action == "change_priority":

            new_priority = request.POST.get("priority", "").strip()

            if new_priority not in Escalation.Priority.values:

                messages.error(
                    request,
                    "Please select a valid priority.",
                )

            elif escalation.priority == new_priority:

                messages.info(
                    request,
                    "The complaint already has this priority.",
                )

            else:

                previous_priority = escalation.priority

                escalation.priority = new_priority
                escalation.save(
                    update_fields=["priority", "updated_at"]
                )

                EscalationAudit.objects.create(
                    escalation=escalation,
                    actor=request.user,
                    action=EscalationAudit.Action.PRIORITY_CHANGED,
                    previous_priority=previous_priority,
                    new_priority=new_priority,
                )

                messages.success(
                    request,
                    "Complaint priority successfully updated.",
                )

        else:

            messages.error(
                request,
                "Invalid management action.",
            )

    return redirect(
        "escalations:management_detail",
        tracking_id=tracking_id,
    )


# =====================================================
# STAFF ESCALATION DASHBOARD
# =====================================================

@login_required
@role_required("STAFF")
def staff_escalations(request):
    business_ids = get_staff_business_ids(request.user)

    escalations = (
        Escalation.objects
        .filter(business_id__in=business_ids)
        .select_related(
            "business",
            "customer__user",
            "visit",
            "assigned_to",
        )
    )

    status = request.GET.get("status", "")
    priority = request.GET.get("priority", "")
    category = request.GET.get("category", "")

    if status in Escalation.Status.values:
        escalations = escalations.filter(status=status)

    if priority in Escalation.Priority.values:
        escalations = escalations.filter(priority=priority)

    if category in Escalation.Category.values:
        escalations = escalations.filter(category=category)

    return render(
        request,
        "escalations/staff_escalations.html",
        {
            "escalations": escalations,
            "selected_status": status,
            "selected_priority": priority,
            "selected_category": category,
            "statuses": Escalation.Status.choices,
            "priorities": Escalation.Priority.choices,
            "categories": Escalation.Category.choices,
        },
    )


# =====================================================
# STAFF ESCALATION DETAILS
# =====================================================

@login_required
@role_required("STAFF")
def staff_escalation_detail(request, tracking_id):
    business_ids = get_staff_business_ids(request.user)

    escalation = get_object_or_404(
        Escalation.objects.select_related(
            "business",
            "customer__user",
            "visit__service",
            "visit__department",
            "assigned_to",
        ).prefetch_related(
            "audit_logs__actor",
            "audit_logs__previous_assigned_to",
            "audit_logs__new_assigned_to",
        ),
        tracking_id=tracking_id,
        business_id__in=business_ids,
    )

    can_manage = (
        escalation.assigned_to_id is None
        or escalation.assigned_to_id == request.user.id
    )

    return render(
        request,
        "escalations/staff_escalation_detail.html",
        {
            "escalation": escalation,
            "can_manage": can_manage,
            "priorities": Escalation.Priority.choices,
            "audit_logs": escalation.audit_logs.all(),
        },
    )


# =====================================================
# STAFF CLAIM ESCALATION
# =====================================================

@login_required
@role_required("STAFF")
@require_POST
def claim_escalation(request, tracking_id):
    business_ids = get_staff_business_ids(request.user)

    with transaction.atomic():
        escalation = get_object_or_404(
            Escalation.objects.select_for_update(),
            tracking_id=tracking_id,
            business_id__in=business_ids,
        )

        if escalation.assigned_to_id is None:
            previous_staff = escalation.assigned_to

            escalation.assigned_to = request.user
            escalation.save(
                update_fields=["assigned_to", "updated_at"]
            )

            EscalationAudit.objects.create(
                escalation=escalation,
                actor=request.user,
                action=EscalationAudit.Action.STAFF_ASSIGNED,
                previous_assigned_to=previous_staff,
                new_assigned_to=request.user,
            )

            messages.success(request, "Complaint assigned to you.")

        elif escalation.assigned_to_id == request.user.id:
            messages.info(
                request,
                "This complaint is already assigned to you.",
            )

        else:
            messages.error(
                request,
                "This complaint is assigned to another staff member.",
            )

    return redirect(
        "escalations:staff_detail",
        tracking_id=tracking_id,
    )


# =====================================================
# STAFF UPDATE ESCALATION
# =====================================================


@login_required
@role_required("STAFF")
@require_POST
def update_escalation(request, tracking_id):
    business_ids = get_staff_business_ids(request.user)

    with transaction.atomic():
        escalation = get_object_or_404(
            Escalation.objects.select_for_update(),
            tracking_id=tracking_id,
            business_id__in=business_ids,
        )

        if escalation.assigned_to_id != request.user.id:
            messages.error(
                request,
                "Claim this complaint before updating it.",
            )
            return redirect(
                "escalations:staff_detail",
                tracking_id=tracking_id,
            )

        action = request.POST.get("action")
        internal_note = request.POST.get("internal_notes", "").strip()
        resolution_message = request.POST.get(
            "resolution_message", ""
        ).strip()

        # Change complaint priority
        if action == "change_priority":
            new_priority = request.POST.get("priority", "").strip()

            if new_priority not in Escalation.Priority.values:
                messages.error(request, "Invalid priority selected.")

            elif new_priority == escalation.priority:
                messages.info(
                    request,
                    "Priority is already set to this value.",
                )

            else:
                previous_priority = escalation.priority
                escalation.priority = new_priority

                escalation.save(
                    update_fields=["priority", "updated_at"]
                )

                EscalationAudit.objects.create(
                    escalation=escalation,
                    actor=request.user,
                    action=EscalationAudit.Action.PRIORITY_CHANGED,
                    previous_priority=previous_priority,
                    new_priority=new_priority,
                )

                messages.success(
                    request,
                    "Complaint priority updated.",
                )

        # Move complaint into review
        elif action == "review":
            if escalation.status != Escalation.Status.OPEN:
                messages.error(
                    request,
                    "Only open complaints can enter review.",
                )

            else:
                previous_status = escalation.status
                new_status = Escalation.Status.IN_REVIEW

                escalation.status = new_status
                escalation.save(
                    update_fields=["status", "updated_at"]
                )

                EscalationAudit.objects.create(
                    escalation=escalation,
                    actor=request.user,
                    action=EscalationAudit.Action.STATUS_CHANGED,
                    previous_status=previous_status,
                    new_status=new_status,
                )

                messages.success(
                    request,
                    "Complaint moved to In Review.",
                )

        # Resolve or reject complaint
        elif action in ["resolve", "reject"]:
            if escalation.status not in [
                Escalation.Status.OPEN,
                Escalation.Status.IN_REVIEW,
            ]:
                messages.error(
                    request,
                    "This complaint is already closed.",
                )

            elif not resolution_message:
                messages.error(
                    request,
                    "Please enter a customer-visible resolution message.",
                )

            else:
                previous_status = escalation.status

                new_status = (
                    Escalation.Status.RESOLVED
                    if action == "resolve"
                    else Escalation.Status.REJECTED
                )

                escalation.status = new_status
                escalation.resolution_message = resolution_message
                escalation.resolved_at = timezone.now()

                escalation.save(
                    update_fields=[
                        "status",
                        "resolution_message",
                        "resolved_at",
                        "updated_at",
                    ]
                )

                EscalationAudit.objects.create(
                    escalation=escalation,
                    actor=request.user,
                    action=EscalationAudit.Action.STATUS_CHANGED,
                    previous_status=previous_status,
                    new_status=new_status,
                )

                messages.success(
                    request,
                    "Complaint status updated.",
                )

        else:
            messages.error(request, "Invalid action.")

        # Save private internal notes and record each addition.
        if internal_note:
            existing_notes = escalation.internal_notes.strip()

            escalation.internal_notes = (
                f"{existing_notes}\n\n{internal_note}"
                if existing_notes
                else internal_note
            )

            escalation.save(
                update_fields=["internal_notes", "updated_at"]
            )

            EscalationAudit.objects.create(
                escalation=escalation,
                actor=request.user,
                action=EscalationAudit.Action.INTERNAL_NOTE_ADDED,
                note=internal_note,
            )

    return redirect(
        "escalations:staff_detail",
        tracking_id=tracking_id,
    )

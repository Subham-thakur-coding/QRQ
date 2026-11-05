from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_http_methods

from accounts.decorators import role_required
from billing.models import Invoice
from core.forms import OwnerAccountProvisionForm, BusinessProfileForm
from core.models import Business, BusinessMembership
from escalations.models import Escalation
from queues.models import QueueTicket
from staff.models import StaffProfile
from counters.models import Counter

User = get_user_model()


@role_required("CUSTOMER", "STAFF", "HR", "ADMIN", "OWNER")
def dashboard(request):
    user = request.user

    dashboard_templates = {
        "CUSTOMER": "core/customer_dashboard.html",
        "STAFF": "core/staff_dashboard.html",
        "HR": "core/hr_dashboard.html",
        "ADMIN": "core/admin_dashboard.html",
        "OWNER": "core/owner_dashboard.html",
    }

    context = {"user": user}

    if user.role == "STAFF":
        context["staff_profile"] = (
            StaffProfile.objects
            .filter(user=user)
            .select_related("department")
            .first()
        )

        context["assigned_counters"] = (
            Counter.objects
            .filter(
                assigned_staff=user,
                is_active=True,
            )
            .select_related("department")
            .order_by("department__name", "name")
        )
    if user.role == "CUSTOMER":
        context["businesses"] = Business.objects.filter(
            is_active=True
        )

        active_statuses = [
            QueueTicket.Status.WAITING,
            QueueTicket.Status.CALLED,
            QueueTicket.Status.ACCEPTED,
            QueueTicket.Status.IN_SERVICE,
        ]

        context["active_tickets"] = (
            QueueTicket.objects.filter(
                visit__customer__user=user,
                status__in=active_statuses,
            )
            .select_related(
                "visit",
                "business",
                "department",
                "visit__service",
                "counter",
            )
            .order_by("-created_at")
        )

        context["pending_invoices"] = (
            Invoice.objects.filter(
                visit__customer__user=user,
                payment_status=Invoice.PaymentStatus.PENDING,
            )
            .select_related("business", "visit")
            .order_by("-created_at")
        )

        context["active_complaints"] = (
            Escalation.objects.filter(
                customer__user=user,
                status__in=[
                    Escalation.Status.OPEN,
                    Escalation.Status.IN_REVIEW,
                ],
            )
            .select_related("business")
            .order_by("-created_at")
        )

    return render(
        request,
        dashboard_templates[user.role],
        context,
    )


@role_required("OWNER")
@require_http_methods(["GET", "POST"])
def owner_account_management(request):
    owned_businesses = Business.objects.filter(
        memberships__user=request.user,
        memberships__role=BusinessMembership.Role.OWNER,
        memberships__is_active=True,
        is_active=True,
    ).distinct().order_by("name")

    if not owned_businesses.exists():
        messages.error(
            request,
            "You do not have an active business assigned to your Owner account.",
        )
        return redirect("core:dashboard")

    form = OwnerAccountProvisionForm(
        request.POST or None,
        owner=request.user,
    )

    selected_business = None
    accounts = BusinessMembership.objects.none()

    if request.method == "POST" and form.is_valid():
        selected_business = form.cleaned_data["business"]
        role = form.cleaned_data["role"]

        try:
            with transaction.atomic():
                # Recheck ownership inside the transaction.
                ownership = BusinessMembership.objects.select_for_update().filter(
                    user=request.user,
                    business=selected_business,
                    role=BusinessMembership.Role.OWNER,
                    is_active=True,
                    business__is_active=True,
                ).exists()

                if not ownership:
                    messages.error(
                        request,
                        "You are not authorized to manage this business.",
                    )
                    return redirect("core:owner_account_management")

                account = User(
                    username=form.cleaned_data["username"],
                    email=form.cleaned_data["email"],
                    phone_number=form.cleaned_data["phone_number"],
                    role=role,
                    is_staff=False,
                    is_superuser=False,
                )
                account.set_password(form.cleaned_data["password1"])
                account.full_clean(exclude=["password"])
                account.save()

                BusinessMembership.objects.create(
                    business=selected_business,
                    user=account,
                    role=role,
                    is_active=True,
                )

            messages.success(
                request,
                f"{role} account '{account.username}' was created successfully.",
            )
            return redirect(
                f"{request.path}?business={selected_business.pk}"
            )

        except IntegrityError:
            form.add_error(
                None,
                "This account could not be created because the username, email, or membership conflicts with an existing record.",
            )

    requested_business_id = (
        request.POST.get("business")
        or request.GET.get("business")
    )

    if requested_business_id:
        selected_business = owned_businesses.filter(
            pk=requested_business_id
        ).first()

    if selected_business is None:
        selected_business = owned_businesses.first()

    if selected_business:
        accounts = BusinessMembership.objects.filter(
            business=selected_business,
            role__in=[
                BusinessMembership.Role.ADMIN,
                BusinessMembership.Role.HR,
            ],
        ).select_related("user").order_by("role", "user__username")

    return render(
        request,
        "core/owner_account_management.html",
        {
            "form": form,
            "businesses": owned_businesses,
            "selected_business": selected_business,
            "accounts": accounts,
        },
    )

# =========================================================
# BUSINESS PROFILE MANAGEMENT
# =========================================================

@login_required
@role_required("HR", "ADMIN", "OWNER")
@require_http_methods(["GET", "POST"])
def business_profile(request):

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    requested_business_id = (
        request.POST.get("business_id")
        or request.GET.get("business")
    )

    if requested_business_id:
        try:
            requested_business_id = int(requested_business_id)
        except (TypeError, ValueError):
            messages.error(request, "Invalid business selection.")
            return redirect("core:business_profile")

        membership = memberships.filter(
            business_id=requested_business_id
        ).first()
    else:
        membership = memberships.first()

    if membership is None:
        messages.error(
            request,
            "You do not have access to this business.",
        )
        return redirect("core:dashboard")

    business = membership.business
    can_manage = request.user.role in ["ADMIN", "OWNER"]

    if request.method == "POST":
        if not can_manage:
            messages.error(
                request,
                "You do not have permission to edit this business profile.",
            )
            return redirect(
                f"{request.path}?business={business.pk}"
            )

        form = BusinessProfileForm(
            request.POST,
            instance=business,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Business profile updated successfully.",
            )

            return redirect(
                f"{request.path}?business={business.pk}"
            )

    else:
        form = BusinessProfileForm(instance=business)

    if not can_manage:
        for field in form.fields.values():
            field.disabled = True

    return render(
        request,
        "core/business_profile.html",
        {
            "business": business,
            "businesses": memberships,
            "form": form,
            "can_manage": can_manage,
            "active_page": "business_profile",
        },
    )

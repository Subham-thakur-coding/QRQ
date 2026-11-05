from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from core.models import BusinessMembership
from departments.forms import DepartmentForm, ServiceForm
from departments.models import Department, Service


# =========================================================
# BUSINESS ACCESS
# =========================================================

def get_department_business(request):
    """
    Return a business the logged-in user is authorized
    to access through an active membership.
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


def department_list_redirect(business):
    url = reverse("departments:department_list")

    if business:
        return redirect(f"{url}?business={business.pk}")

    return redirect(url)


# =========================================================
# DEPARTMENT MANAGEMENT
# =========================================================

@login_required
@role_required("HR", "ADMIN", "OWNER")
def department_list(request):

    business = get_department_business(request)

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    departments = Department.objects.none()

    if business:
        departments = Department.objects.filter(
            business=business
        ).annotate(
            service_count=Count("services")
        ).prefetch_related("services")

    context = {
        "business": business,
        "businesses": memberships,
        "departments": departments,
        "can_manage": request.user.role in ["ADMIN", "OWNER"],
    }

    return render(
        request,
        "departments/department_list.html",
        context,
    )


@login_required
@role_required("ADMIN", "OWNER")
def department_create(request):

    business = get_department_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return department_list_redirect(None)

    if request.method == "POST":
        form = DepartmentForm(
            request.POST,
            business=business,
        )

        if form.is_valid():
            department = form.save(commit=False)
            department.business = business
            department.save()

            messages.success(
                request,
                "Department created successfully.",
            )

            return department_list_redirect(business)

    else:
        form = DepartmentForm(business=business)

    return render(
        request,
        "departments/department_form.html",
        {
            "form": form,
            "business": business,
            "page_title": "Create Department",
        },
    )


@login_required
@role_required("ADMIN", "OWNER")
def department_edit(request, department_id):

    business = get_department_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return department_list_redirect(None)

    department = get_object_or_404(
        Department,
        pk=department_id,
        business=business,
    )

    if request.method == "POST":
        form = DepartmentForm(
            request.POST,
            instance=department,
            business=business,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Department updated successfully.",
            )

            return department_list_redirect(business)

    else:
        form = DepartmentForm(
            instance=department,
            business=business,
        )

    return render(
        request,
        "departments/department_form.html",
        {
            "form": form,
            "business": business,
            "department": department,
            "page_title": "Edit Department",
        },
    )


@login_required
@require_POST
@role_required("ADMIN", "OWNER")
def department_toggle_status(request, department_id):

    business = get_department_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return department_list_redirect(None)

    department = get_object_or_404(
        Department,
        pk=department_id,
        business=business,
    )

    department.is_active = not department.is_active
    department.save(update_fields=["is_active"])

    status = "activated" if department.is_active else "deactivated"

    messages.success(
        request,
        f"Department {status} successfully.",
    )

    return department_list_redirect(business)


# =========================================================
# SERVICE MANAGEMENT
# =========================================================

@login_required
@role_required("ADMIN", "OWNER")
def service_create(request, department_id):

    business = get_department_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return department_list_redirect(None)

    department = get_object_or_404(
        Department,
        pk=department_id,
        business=business,
    )

    if request.method == "POST":
        form = ServiceForm(request.POST)

        if form.is_valid():
            service = form.save(commit=False)
            service.department = department
            service.save()

            messages.success(
                request,
                "Service created successfully.",
            )

            return department_list_redirect(business)

    else:
        form = ServiceForm()

    return render(
        request,
        "departments/service_form.html",
        {
            "form": form,
            "business": business,
            "department": department,
            "page_title": "Create Service",
        },
    )


@login_required
@role_required("ADMIN", "OWNER")
def service_edit(request, department_id, service_id):

    business = get_department_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return department_list_redirect(None)

    department = get_object_or_404(
        Department,
        pk=department_id,
        business=business,
    )

    service = get_object_or_404(
        Service,
        pk=service_id,
        department=department,
    )

    if request.method == "POST":
        form = ServiceForm(
            request.POST,
            instance=service,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Service updated successfully.",
            )

            return department_list_redirect(business)

    else:
        form = ServiceForm(instance=service)

    return render(
        request,
        "departments/service_form.html",
        {
            "form": form,
            "business": business,
            "department": department,
            "service": service,
            "page_title": "Edit Service",
        },
    )


@login_required
@require_POST
@role_required("ADMIN", "OWNER")
def service_toggle_status(request, department_id, service_id):

    business = get_department_business(request)

    if not business:
        messages.error(
            request,
            "No authorized business is available.",
        )
        return department_list_redirect(None)

    department = get_object_or_404(
        Department,
        pk=department_id,
        business=business,
    )

    service = get_object_or_404(
        Service,
        pk=service_id,
        department=department,
    )

    service.is_active = not service.is_active
    service.save(update_fields=["is_active"])

    status = "activated" if service.is_active else "deactivated"

    messages.success(
        request,
        f"Service {status} successfully.",
    )

    return department_list_redirect(business)

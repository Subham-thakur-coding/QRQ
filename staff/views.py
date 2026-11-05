
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date

from core.models import BusinessMembership
from staff.forms import AttendanceCorrectionForm
from accounts.decorators import role_required
from staff.models import Attendance, LeaveRequest, StaffProfile


def get_active_staff_profile(user):
    return StaffProfile.objects.filter(
        user=user,
        is_active_employee=True,
        user__is_active=True,
    ).select_related(
        "user",
        "department",
        "department__business",
    ).first()


@login_required
@role_required("STAFF")
def attendance(request):

    employee = get_active_staff_profile(request.user)

    if employee is None:
        messages.error(
            request,
            "Your active employee profile could not be found. Contact HR.",
        )
        return redirect("core:dashboard")

    today = timezone.localdate()

    today_attendance = Attendance.objects.filter(
        employee=employee,
        date=today,
    ).first()

    attendance_records = Attendance.objects.filter(
        employee=employee,
    ).order_by("-date")[:30]

    return render(
        request,
        "staff/attendance.html",
        {
            "employee": employee,
            "today": today,
            "today_attendance": today_attendance,
            "attendance_records": attendance_records,
        },
    )


@login_required
@role_required("STAFF")
@require_POST
def check_in(request):

    employee = get_active_staff_profile(request.user)

    if employee is None:
        messages.error(request, "Your active employee profile was not found.")
        return redirect("core:dashboard")

    today = timezone.localdate()

    existing = Attendance.objects.filter(
        employee=employee,
        date=today,
    ).first()

    if existing:
        messages.warning(
            request,
            "You already have an attendance record for today.",
        )
        return redirect("staff:attendance")

    try:
        with transaction.atomic():
            Attendance.objects.create(
                employee=employee,
                date=today,
                check_in=timezone.now(),
            )

        messages.success(request, "Check-in recorded successfully.")

    except IntegrityError:
        messages.warning(
            request,
            "Today's attendance has already been recorded.",
        )

    return redirect("staff:attendance")


@login_required
@role_required("STAFF")
@require_POST
def check_out(request):

    employee = get_active_staff_profile(request.user)

    if employee is None:
        messages.error(request, "Your active employee profile was not found.")
        return redirect("core:dashboard")

    today = timezone.localdate()

    attendance_record = Attendance.objects.filter(
        employee=employee,
        date=today,
    ).first()

    if attendance_record is None:
        messages.error(
            request,
            "Please check in before checking out.",
        )

    elif attendance_record.check_out is not None:
        messages.warning(
            request,
            "You have already checked out today.",
        )

    else:
        attendance_record.check_out = timezone.now()
        attendance_record.save(update_fields=["check_out", "updated_at"])

        messages.success(
            request,
            "Check-out recorded successfully.",
        )

    return redirect("staff:attendance")


from staff.forms import LeaveRequestForm


@login_required
@role_required("STAFF")
def leave_list(request):

    employee = get_active_staff_profile(request.user)

    if employee is None:
        messages.error(request, "Your active employee profile was not found.")
        return redirect("core:dashboard")

    leave_requests = LeaveRequest.objects.filter(
        employee=employee,
    ).select_related(
        "reviewed_by",
    ).order_by("-created_at")

    return render(
        request,
        "staff/leave_list.html",
        {
            "employee": employee,
            "leave_requests": leave_requests,
        },
    )


@login_required
@role_required("STAFF")
def leave_create(request):

    employee = get_active_staff_profile(request.user)

    if employee is None:
        messages.error(request, "Your active employee profile was not found.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = LeaveRequestForm(request.POST)

        if form.is_valid():
            start_date = form.cleaned_data["start_date"]
            end_date = form.cleaned_data["end_date"]

            overlapping_request = LeaveRequest.objects.filter(
                employee=employee,
                status__in=[
                    LeaveRequest.Status.PENDING,
                    LeaveRequest.Status.APPROVED,
                ],
                start_date__lte=end_date,
                end_date__gte=start_date,
            ).exists()

            if overlapping_request:
                form.add_error(
                    None,
                    "You already have a pending or approved leave request covering these dates.",
                )

            else:
                leave_request = form.save(commit=False)
                leave_request.employee = employee
                leave_request.status = LeaveRequest.Status.PENDING
                leave_request.save()

                messages.success(
                    request,
                    "Your leave request has been submitted successfully.",
                )

                return redirect("staff:leave_list")

    else:
        form = LeaveRequestForm()

    return render(
        request,
        "staff/leave_form.html",
        {
            "form": form,
            "employee": employee,
        },
    )


# =========================================================
# ADMIN / OWNER ATTENDANCE MANAGEMENT
# =========================================================

def get_attendance_management_business(request):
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


def attendance_management_redirect(business, attendance_date=None):
    from django.urls import reverse

    url = reverse("staff:attendance_management")
    query = f"?business={business.pk}"

    if attendance_date:
        query += f"&date={attendance_date.isoformat()}"

    return redirect(f"{url}{query}")


@login_required
@role_required("HR", "ADMIN", "OWNER")
def attendance_management(request):

    business = get_attendance_management_business(request)

    memberships = BusinessMembership.objects.filter(
        user=request.user,
        role=request.user.role,
        is_active=True,
        business__is_active=True,
    ).select_related("business")

    if business is None:
        messages.error(
            request,
            "You do not have access to an active business.",
        )
        return redirect("core:dashboard")

    selected_date = parse_date(request.GET.get("date", ""))

    if selected_date is None:
        selected_date = timezone.localdate()

    attendance_records = Attendance.objects.filter(
        employee__department__business=business,
        date=selected_date,
    ).select_related(
        "employee",
        "employee__user",
        "employee__department",
    ).order_by("employee__employee_id")

    return render(
        request,
        "staff/attendance_management.html",
        {
            "business": business,
            "businesses": memberships,
            "selected_date": selected_date,
            "attendance_records": attendance_records,
        },
    )


@login_required
@role_required("HR", "ADMIN", "OWNER")
def attendance_correction(request, attendance_id=None):

    business = get_attendance_management_business(request)

    if business is None:
        messages.error(
            request,
            "You do not have access to an active business.",
        )
        return redirect("core:dashboard")

    attendance_record = None

    if attendance_id is not None:
        attendance_record = get_object_or_404(
            Attendance.objects.select_related(
                "employee",
                "employee__department",
            ),
            pk=attendance_id,
            employee__department__business=business,
        )

    if request.method == "POST":
        form = AttendanceCorrectionForm(
            request.POST,
            instance=attendance_record,
            business=business,
        )

        if form.is_valid():
            try:
                with transaction.atomic():

                    if attendance_record is not None:
                        attendance_record = Attendance.objects.select_for_update().get(
                            pk=attendance_record.pk,
                            employee__department__business=business,
                        )

                        # Copy validated form values onto the freshly locked record.
                        for field_name in form._meta.fields: # type: ignore
                            if field_name in form.cleaned_data:
                                setattr(
                                    attendance_record,
                                    field_name,
                                    form.cleaned_data[field_name],
                                )

                        form.instance = attendance_record

                    corrected_record = form.save(commit=False)
                    corrected_record.full_clean()
                    corrected_record.save()

                messages.success(
                    request,
                    "Attendance record saved successfully.",
                )

                return attendance_management_redirect(
                    business,
                    corrected_record.date,
                )

            except IntegrityError:
                form.add_error(
                    None,
                    "An attendance record already exists for this employee and date.",
                )

            except ValidationError as error:
                form.add_error(None, error)

    else:
        form = AttendanceCorrectionForm(
            instance=attendance_record,
            business=business,
        )

    return render(
        request,
        "staff/attendance_correction.html",
        {
            "business": business,
            "form": form,
            "attendance_record": attendance_record,
        },
    )

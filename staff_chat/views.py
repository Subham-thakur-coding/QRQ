
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import (
    require_GET,
    require_POST,
    require_http_methods,
)

from core.models import Business, BusinessMembership

from staff_chat.models import (
    DMConversation,
    GroupConversation,
    GroupMembership,
)
from staff_chat.permissions import (
    get_active_staff_business,
    can_access_dm,
    can_access_group,
    can_monitor_dm,
    can_manage_group,
)
from staff_chat.services import (
    get_or_create_dm,
    create_group as create_group_service,
    add_group_member as add_group_member_service,
    remove_group_member as remove_group_member_service,
    monitor_dm as monitor_dm_service,
    mark_message_read,
)


User = get_user_model()


def _get_hr_businesses(user):
    """Return active businesses for which the user has active HR membership."""

    business_ids = BusinessMembership.objects.filter(
        user=user,
        role="HR",
        is_active=True,
        business__is_active=True,
    ).values_list("business_id", flat=True)

    return Business.objects.filter(
        pk__in=business_ids,
        is_active=True,
    ).distinct()


def _get_authorized_businesses(user):
    """Return businesses available to an eligible STAFF or HR user."""

    if user.role == "STAFF":
        business = get_active_staff_business(user)

        if business is None:
            return Business.objects.none()

        return Business.objects.filter(
            pk=business.pk,
            is_active=True,
        )

    if user.role == "HR":
        return _get_hr_businesses(user)

    return Business.objects.none()


def _get_eligible_staff(businesses, exclude_user_id=None):
    """Return active, eligible staff belonging to supplied businesses."""

    queryset = User.objects.filter(
        role="STAFF",
        is_active=True,
        staff_profile__is_active_employee=True,
        staff_profile__department__is_active=True,
        staff_profile__department__business__in=businesses,
        staff_profile__department__business__is_active=True,
    ).select_related(
        "staff_profile",
        "staff_profile__department",
        "staff_profile__department__business",
    )

    if exclude_user_id is not None:
        queryset = queryset.exclude(pk=exclude_user_id)

    return queryset.distinct().order_by(
        "first_name",
        "last_name",
        "username",
    )


def _get_recent_messages(conversation):
    """Return the latest 100 messages in chronological order."""

    queryset = conversation.messages.select_related("sender")

    return list(
        queryset.order_by("-created_at", "-pk")[:100]
    )[::-1]


@login_required
@require_GET
def chat_inbox(request):
    """Main chat inbox for STAFF and HR group conversations."""

    if request.user.role not in ("STAFF", "HR"):
        return HttpResponseForbidden(
            "You do not have access to Staff Chat."
        )

    businesses = _get_authorized_businesses(request.user)

    if not businesses.exists():
        return HttpResponseForbidden(
            "You are not eligible for Staff Chat."
        )

    dm_conversations = DMConversation.objects.none()

    staff_directory = _get_eligible_staff(
        businesses,
        exclude_user_id=(
            request.user.pk
            if request.user.role == "STAFF"
            else None
        ),
    )

    if request.user.role == "STAFF":
        business = get_active_staff_business(request.user)

        if business is None:
            return HttpResponseForbidden(
                "You are not eligible for Staff Chat."
            )

        dm_conversations = DMConversation.objects.filter(
            business=business,
        ).filter(
            Q(participant_one=request.user)
            | Q(participant_two=request.user)
        ).select_related(
            "participant_one",
            "participant_two",
            "business",
        ).order_by("-updated_at")

    group_memberships = GroupMembership.objects.filter(
        user=request.user,
        is_active=True,
        group__business__in=businesses,
        group__is_active=True,
    ).select_related(
        "group",
        "group__business",
    ).order_by("-group__updated_at")

    return render(
        request,
        "staff_chat/inbox.html",
        {
            "dm_conversations": dm_conversations,
            "group_memberships": group_memberships,
            "businesses": businesses,
            "staff_directory": staff_directory,
            "is_hr": request.user.role == "HR",
        },
    )


@login_required
@require_POST
def open_dm(request, user_id):
    """Create or retrieve a private DM through a CSRF-protected POST."""

    if request.user.role != "STAFF":
        return HttpResponseForbidden(
            "Only staff members can open private DMs."
        )

    business = get_active_staff_business(request.user)

    if business is None:
        return HttpResponseForbidden(
            "You are not eligible for Staff Chat."
        )

    other_user = get_object_or_404(
        User,
        pk=user_id,
        role="STAFF",
        is_active=True,
    )

    try:
        conversation = get_or_create_dm(
            request.user,
            other_user,
        )
    except (PermissionDenied, ValidationError) as exc:
        return HttpResponseForbidden(str(exc))

    return redirect(
        "staff_chat:dm_conversation",
        conversation_id=conversation.pk,
    )


@login_required
@require_GET
def dm_conversation(request, conversation_id):
    """Display a private DM to one of its eligible staff participants."""

    if request.user.role != "STAFF":
        return HttpResponseForbidden(
            "Only staff members can access private DMs."
        )

    conversation = get_object_or_404(
        DMConversation.objects.select_related(
            "business",
            "participant_one",
            "participant_two",
        ),
        pk=conversation_id,
    )

    if not can_access_dm(request.user, conversation):
        return HttpResponseForbidden(
            "You cannot access this conversation."
        )

    message_list = _get_recent_messages(conversation)

    other_user = (
        conversation.participant_two
        if conversation.participant_one_id == request.user.pk
        else conversation.participant_one
    )

    return render(
        request,
        "staff_chat/dm_conversation.html",
        {
            "conversation": conversation,
            "other_user": other_user,
            "chat_messages": message_list,
            "read_only": False,
        },
    )


@login_required
@require_GET
def group_list(request):
    """List active groups available to STAFF and HR."""

    if request.user.role not in ("STAFF", "HR"):
        return HttpResponseForbidden(
            "You do not have access to Staff Chat."
        )

    businesses = _get_authorized_businesses(request.user)

    if not businesses.exists():
        return HttpResponseForbidden(
            "You are not eligible for Staff Chat."
        )

    group_memberships = GroupMembership.objects.filter(
        user=request.user,
        is_active=True,
        group__business__in=businesses,
        group__is_active=True,
    ).select_related(
        "group",
        "group__business",
        "group__created_by",
    ).order_by("-group__updated_at")

    return render(
        request,
        "staff_chat/group_list.html",
        {
            "group_memberships": group_memberships,
            "is_hr": request.user.role == "HR",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def create_group(request):
    """Allow authorized HR users to create groups."""

    if request.user.role != "HR":
        return HttpResponseForbidden(
            "Only HR can create groups."
        )

    businesses = _get_hr_businesses(request.user)

    if not businesses.exists():
        return HttpResponseForbidden(
            "You do not have an active HR membership."
        )

    if request.method == "POST":
        business_id = request.POST.get("business_id")
        name = request.POST.get("name", "")

        business = get_object_or_404(
            businesses,
            pk=business_id,
        )

        try:
            group = create_group_service(
                request.user,
                business,
                name,
            )
        except (PermissionDenied, ValidationError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request,
                "Group created successfully.",
            )

            return redirect(
                "staff_chat:group_conversation",
                group_id=group.pk,
            )

    return render(
        request,
        "staff_chat/create_group.html",
        {
            "businesses": businesses,
        },
    )


@login_required
@require_GET
def group_conversation(request, group_id):
    """Display messages for an authorized active group member."""

    if request.user.role not in ("STAFF", "HR"):
        return HttpResponseForbidden(
            "You do not have access to group chat."
        )

    group = get_object_or_404(
        GroupConversation.objects.select_related(
            "business",
            "created_by",
        ),
        pk=group_id,
    )

    if not can_access_group(request.user, group):
        return HttpResponseForbidden(
            "You are not an active group member."
        )

    message_list = _get_recent_messages(group)

    memberships = group.memberships.filter(
        is_active=True,
    ).select_related(
        "user",
        "user__staff_profile",
        "user__staff_profile__department",
    ).order_by(
        "user__first_name",
        "user__last_name",
        "user__username",
    )

    can_manage = can_manage_group(
        request.user,
        group,
    )

    available_staff = User.objects.none()

    if can_manage:
        active_member_ids = group.memberships.filter(
            is_active=True,
        ).values_list(
            "user_id",
            flat=True,
        )

        group_businesses = Business.objects.filter(
            pk=group.business_id,
            is_active=True,
        )

        available_staff = _get_eligible_staff(
            group_businesses,
        ).exclude(
            pk__in=active_member_ids,
        )

    return render(
        request,
        "staff_chat/group_conversation.html",
        {
            "group": group,
            "group_memberships": memberships,
            "chat_messages": message_list,
            "can_manage": can_manage,
            "available_staff": available_staff,
            "read_only": False,
        },
    )


@login_required
@require_POST
def add_group_member(request, group_id):
    """Allow the HR group creator to add eligible staff members."""

    if request.user.role != "HR":
        return HttpResponseForbidden(
            "Only HR can manage group membership."
        )

    group = get_object_or_404(
        GroupConversation,
        pk=group_id,
    )

    if not can_manage_group(request.user, group):
        return HttpResponseForbidden(
            "You cannot manage this group."
        )

    target_user = get_object_or_404(
        User,
        pk=request.POST.get("user_id"),
        role="STAFF",
        is_active=True,
    )

    try:
        add_group_member_service(
            request.user,
            group,
            target_user,
        )
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            "Staff member added successfully.",
        )

    return redirect(
        "staff_chat:group_conversation",
        group_id=group.pk,
    )


@login_required
@require_POST
def remove_group_member(request, group_id, user_id):
    """Allow the HR group creator to remove a group member."""

    if request.user.role != "HR":
        return HttpResponseForbidden(
            "Only HR can manage group membership."
        )

    group = get_object_or_404(
        GroupConversation,
        pk=group_id,
    )

    if not can_manage_group(request.user, group):
        return HttpResponseForbidden(
            "You cannot manage this group."
        )

    target_user = get_object_or_404(
        User,
        pk=user_id,
    )

    try:
        remove_group_member_service(
            request.user,
            group,
            target_user,
        )
    except (PermissionDenied, ValidationError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            "Staff member removed successfully.",
        )

    return redirect(
        "staff_chat:group_conversation",
        group_id=group.pk,
    )


@login_required
@require_GET
def monitoring_dashboard(request):
    """Separate HR-only dashboard for audited, read-only DM monitoring."""

    if request.user.role != "HR":
        return HttpResponseForbidden(
            "Only HR can access chat monitoring."
        )

    businesses = _get_hr_businesses(request.user)

    if not businesses.exists():
        return HttpResponseForbidden(
            "You do not have an active HR membership."
        )

    conversations = DMConversation.objects.filter(
        business__in=businesses,
    ).select_related(
        "business",
        "participant_one",
        "participant_two",
    ).order_by("-updated_at")

    return render(
        request,
        "staff_chat/monitoring_dashboard.html",
        {
            "conversations": conversations,
            "businesses": businesses,
        },
    )


@login_required
@require_GET
def monitor_dm(request, conversation_id):
    """Provide HR with separately audited, read-only access to a staff DM."""

    if request.user.role != "HR":
        return HttpResponseForbidden(
            "Only HR can monitor staff conversations."
        )

    conversation = get_object_or_404(
        DMConversation.objects.select_related(
            "business",
            "participant_one",
            "participant_two",
        ),
        pk=conversation_id,
    )

    if not can_monitor_dm(request.user, conversation):
        return HttpResponseForbidden(
            "You cannot monitor this conversation."
        )

    chat_messages = list(
        monitor_dm_service(
            request.user,
            conversation,
        ).order_by("-created_at")[:100]
    )[::-1]

    return render(
        request,
        "staff_chat/monitor_dm.html",
        {
            "conversation": conversation,
            "chat_messages": chat_messages,
            "read_only": True,
        },
    )


from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from staff_chat.models import (
    DMConversation,
    GroupConversation,
    GroupMembership,
    Message,
    MessageReadReceipt,
    ChatAuditLog,
    ChatPresenceConnection,
)

from staff_chat.permissions import (
    get_active_staff_business,
    is_active_staff_for_business,
    is_active_hr_for_business,
    can_access_dm,
    can_monitor_dm,
    can_access_group,
    can_manage_group,
)


def _validate_message_body(body):
    """Validate and normalize a chat message."""

    if not isinstance(body, str) or not body.strip():
        raise ValidationError("Message cannot be empty.")

    body = body.strip()

    if len(body) > 5000:
        raise ValidationError("Message cannot exceed 5000 characters.")

    return body


@transaction.atomic
def get_or_create_dm(user, other_user):
    """Create or retrieve a private DM between two eligible staff members."""

    business = get_active_staff_business(user)

    if business is None:
        raise PermissionDenied("You are not eligible for staff chat.")

    other_business = get_active_staff_business(other_user)

    if other_business is None or other_business.pk != business.pk:
        raise PermissionDenied(
            "You can only message active staff in your own business."
        )

    if user.pk == other_user.pk:
        raise ValidationError("You cannot create a DM with yourself.")

    participant_one_id = min(user.pk, other_user.pk)
    participant_two_id = max(user.pk, other_user.pk)

    conversation, _ = DMConversation.objects.get_or_create(
        business=business,
        participant_one_id=participant_one_id,
        participant_two_id=participant_two_id,
    )

    return conversation


@transaction.atomic
def send_dm_message(sender, conversation, body):
    """Only eligible DM participants can send messages."""

    if not can_access_dm(sender, conversation):
        raise PermissionDenied(
            "You cannot send messages in this conversation."
        )

    body = _validate_message_body(body)

    message = Message(
        dm_conversation=conversation,
        sender=sender,
        body=body,
    )

    message.full_clean()
    message.save()

    DMConversation.objects.filter(pk=conversation.pk).update(
        updated_at=timezone.now()
    )

    return message


@transaction.atomic
def create_group(hr_user, business, name):
    """Only authorized HR users can create groups."""

    if not is_active_hr_for_business(hr_user, business):
        raise PermissionDenied(
            "Only authorized HR users can create groups."
        )

    if not isinstance(name, str) or not name.strip():
        raise ValidationError("Group name cannot be empty.")

    name = name.strip()

    if len(name) > 120:
        raise ValidationError("Group name cannot exceed 120 characters.")

    group = GroupConversation.objects.create(
        business=business,
        name=name,
        created_by=hr_user,
    )

    # Automatically include the HR creator as an active member.
    GroupMembership.objects.create(
        group=group,
        user=hr_user,
        added_by=hr_user,
    )

    ChatAuditLog.objects.create(
        business=business,
        actor=hr_user,
        action=ChatAuditLog.Action.GROUP_CREATED,
        group_conversation=group,
        details={"group_name": name},
    )

    return group


@transaction.atomic
def add_group_member(hr_user, group, target_user):
    """Allow the authorized HR creator to add eligible staff members."""

    group = GroupConversation.objects.select_for_update().select_related(
        "business",
        "created_by",
    ).get(pk=group.pk)

    if not can_manage_group(hr_user, group):
        raise PermissionDenied("You cannot manage this group.")

    if not group.is_active:
        raise ValidationError("This group is inactive.")

    if not is_active_staff_for_business(target_user, group.business):
        raise PermissionDenied(
            "Only active staff from this business can join the group."
        )

    existing = GroupMembership.objects.filter(
        group=group,
        user=target_user,
        is_active=True,
    ).exists()

    if existing:
        raise ValidationError(
            "This user is already an active group member."
        )

    membership = GroupMembership.objects.create(
        group=group,
        user=target_user,
        added_by=hr_user,
    )

    ChatAuditLog.objects.create(
        business=group.business,
        actor=hr_user,
        action=ChatAuditLog.Action.MEMBER_ADDED,
        group_conversation=group,
        target_user=target_user,
    )

    return membership


@transaction.atomic
def remove_group_member(hr_user, group, target_user):
    """Deactivate a staff member's group membership."""

    group = GroupConversation.objects.select_for_update().select_related(
        "business",
        "created_by",
    ).get(pk=group.pk)

    if not can_manage_group(hr_user, group):
        raise PermissionDenied("You cannot manage this group.")

    if not group.is_active:
        raise ValidationError("This group is inactive.")

    if target_user.pk == group.created_by_id:
        raise ValidationError(
            "The HR group creator cannot be removed."
        )

    membership = GroupMembership.objects.select_for_update().filter(
        group=group,
        user=target_user,
        is_active=True,
    ).first()

    if membership is None:
        raise ValidationError(
            "This user is not an active group member."
        )

    membership.is_active = False
    membership.left_at = timezone.now()

    membership.save(
        update_fields=["is_active", "left_at"]
    )

    ChatAuditLog.objects.create(
        business=group.business,
        actor=hr_user,
        action=ChatAuditLog.Action.MEMBER_REMOVED,
        group_conversation=group,
        target_user=target_user,
    )

    return membership


@transaction.atomic
def send_group_message(sender, group, body):
    """Only eligible active group members can send messages."""

    group = GroupConversation.objects.select_for_update().select_related(
        "business",
        "created_by",
    ).get(pk=group.pk)

    if not group.is_active or not can_access_group(sender, group):
        raise PermissionDenied(
            "You cannot send messages in this group."
        )

    body = _validate_message_body(body)

    message = Message(
        group_conversation=group,
        sender=sender,
        body=body,
    )

    message.full_clean()
    message.save()

    GroupConversation.objects.filter(pk=group.pk).update(
        updated_at=timezone.now()
    )

    return message


@transaction.atomic
def monitor_dm(hr_user, conversation):
    """
    Provide HR with audited, read-only DM access.

    HR never becomes a DM participant.
    Private message bodies are never stored in audit records.
    """

    if not can_monitor_dm(hr_user, conversation):
        raise PermissionDenied(
            "You cannot monitor this conversation."
        )

    ChatAuditLog.objects.create(
        business=conversation.business,
        actor=hr_user,
        action=ChatAuditLog.Action.DM_MONITORED,
        dm_conversation=conversation,
        details={"access_type": "read_only"},
    )

    return conversation.messages.select_related(
        "sender"
    ).order_by("created_at")


@transaction.atomic
def mark_message_read(user, message):
    """Create a read receipt for an authorized conversation participant."""

    if message.dm_conversation_id:
        if not can_access_dm(user, message.dm_conversation):
            raise PermissionDenied(
                "You cannot access this message."
            )

    elif message.group_conversation_id:
        if not can_access_group(user, message.group_conversation):
            raise PermissionDenied(
                "You cannot access this message."
            )

    else:
        raise ValidationError(
            "Message has no valid conversation."
        )

    if message.sender_id == user.pk:
        return None

    receipt, _ = MessageReadReceipt.objects.get_or_create(
        message=message,
        user=user,
    )

    return receipt


# ---------------------------------------------------------
# STAFF CHAT PRESENCE
# ---------------------------------------------------------

PRESENCE_HEARTBEAT_TIMEOUT = 90


def _presence_cutoff():
    """Return the earliest timestamp considered an active connection."""

    return timezone.now() - timedelta(
        seconds=PRESENCE_HEARTBEAT_TIMEOUT
    )


def _lock_presence_user(user):
    """
    Lock the user's database row.

    All presence registration, heartbeat, disconnect and stale
    cleanup operations use this lock to serialize changes for
    the same user.
    """

    User = get_user_model()

    return User.objects.select_for_update().get(
        pk=user.pk
    )


@transaction.atomic
def register_presence_connection(user, business, connection_id):
    """
    Register one active Staff Chat WebSocket connection.

    Multiple tabs or devices can have independent connections.

    Returns True only when the user transitions from offline
    to online.
    """

    if not is_active_staff_for_business(user, business):
        raise PermissionDenied(
            "Only eligible staff can register chat presence."
        )

    _lock_presence_user(user)

    # Recheck authorization after acquiring the user lock.
    if not is_active_staff_for_business(user, business):
        raise PermissionDenied(
            "Your staff chat access is no longer active."
        )

    now = timezone.now()
    cutoff = now - timedelta(
        seconds=PRESENCE_HEARTBEAT_TIMEOUT
    )

    was_online = ChatPresenceConnection.objects.filter(
        user=user,
        business=business,
        last_heartbeat__gte=cutoff,
    ).exists()

    # Never silently transfer an existing connection ID
    # from one user or business to another.
    existing_connection = ChatPresenceConnection.objects.filter(
        connection_id=connection_id,
    ).first()

    if existing_connection is not None:
        if (
            existing_connection.user_id != user.pk
            or existing_connection.business_id != business.pk
        ):
            raise ValidationError(
                "This presence connection ID is already in use."
            )

        existing_connection.last_heartbeat = now
        existing_connection.save(
            update_fields=["last_heartbeat"]
        )

    else:
        ChatPresenceConnection.objects.create(
            connection_id=connection_id,
            user=user,
            business=business,
            last_heartbeat=now,
        )

    return not was_online


@transaction.atomic
def heartbeat_presence_connection(user, business, connection_id):
    """
    Refresh an existing connection heartbeat.

    Returns False if the connection is missing, expired or
    the staff member is no longer eligible.
    """

    _lock_presence_user(user)

    connection = ChatPresenceConnection.objects.filter(
        connection_id=connection_id,
        user=user,
        business=business,
    ).first()

    if connection is None:
        return False

    if not is_active_staff_for_business(user, business):
        connection.delete()
        return False

    cutoff = _presence_cutoff()

    if connection.last_heartbeat < cutoff:
        connection.delete()
        return False

    ChatPresenceConnection.objects.filter(
        pk=connection.pk
    ).update(
        last_heartbeat=timezone.now()
    )

    return True


@transaction.atomic
def unregister_presence_connection(user, business, connection_id):
    """
    Remove one WebSocket connection.

    Returns True only when this was the user's last active
    connection in the business.
    """

    _lock_presence_user(user)

    ChatPresenceConnection.objects.filter(
        connection_id=connection_id,
        user=user,
        business=business,
    ).delete()

    still_online = ChatPresenceConnection.objects.filter(
        user=user,
        business=business,
        last_heartbeat__gte=_presence_cutoff(),
    ).exists()

    return not still_online


@transaction.atomic
def cleanup_stale_presence_connections(business):
    """
    Delete expired connections for one business.

    Returns the user IDs who transitioned from online to offline.

    The caller must broadcast these offline transitions through
    the Channels business presence group.

    User rows are locked in a consistent order to prevent a
    heartbeat from racing with stale connection cleanup.
    """

    if business is None:
        return []

    now = timezone.now()
    cutoff = now - timedelta(
        seconds=PRESENCE_HEARTBEAT_TIMEOUT
    )

    stale_user_ids = list(
        ChatPresenceConnection.objects.filter(
            business=business,
            last_heartbeat__lt=cutoff,
        )
        .values_list(
            "user_id",
            flat=True,
        )
        .distinct()
        .order_by("user_id")
    )

    if not stale_user_ids:
        return []

    User = get_user_model()

    # Lock all affected users in a consistent order.
    locked_user_ids = list(
        User.objects.select_for_update()
        .filter(pk__in=stale_user_ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )

    # Recheck stale records after obtaining the locks.
    # A concurrent heartbeat may have refreshed a connection.
    ChatPresenceConnection.objects.filter(
        business=business,
        user_id__in=locked_user_ids,
        last_heartbeat__lt=cutoff,
    ).delete()

    # Only report users who now have no active connection.
    still_online_ids = set(
        ChatPresenceConnection.objects.filter(
            business=business,
            user_id__in=locked_user_ids,
            last_heartbeat__gte=_presence_cutoff(),
        )
        .values_list(
            "user_id",
            flat=True,
        )
        .distinct()
    )

    return [
        user_id
        for user_id in locked_user_ids
        if user_id not in still_online_ids
    ]


def get_online_staff_ids(business):
    """
    Return eligible online staff IDs for one business.

    This function intentionally does not delete stale connections.
    Stale cleanup must be handled separately so that offline
    transitions can be broadcast instead of silently discarded.

    HR, Admin, Owner and Customer accounts are never returned.
    """

    if business is None or not business.is_active:
        return []

    cutoff = _presence_cutoff()

    online_connection_user_ids = (
        ChatPresenceConnection.objects.filter(
            business=business,
            last_heartbeat__gte=cutoff,
        )
        .values_list(
            "user_id",
            flat=True,
        )
        .distinct()
    )

    User = get_user_model()

    return list(
        User.objects.filter(
            pk__in=online_connection_user_ids,
            is_active=True,
            role="STAFF",
            staff_profile__is_active_employee=True,
            staff_profile__department__is_active=True,
            staff_profile__department__business=business,
        )
        .values_list("pk", flat=True)
        .distinct()
    )

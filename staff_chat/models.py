
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.contrib.auth import get_user_model

from core.models import Business


class DMConversation(models.Model):
    """
    Private one-to-one conversation between exactly two staff members.

    participant_one_id must be smaller than participant_two_id.
    This also prevents duplicate conversations with reversed participants.
    """

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name="staff_dm_conversations",
    )

    participant_one = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_dm_as_first",
    )

    participant_two = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_dm_as_second",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(participant_one__lt=F("participant_two")),
                name="chat_dm_distinct_ordered_users",
            ),
            models.UniqueConstraint(
                fields=["business", "participant_one", "participant_two"],
                name="chat_unique_business_dm",
            ),
        ]
        indexes = [
            models.Index(fields=["business", "-updated_at"]),
        ]

    @property
    def participants(self):
        """Query both DM participants through a common interface."""
        User = get_user_model()
        return User.objects.filter(
            pk__in=[self.participant_one_id, self.participant_two_id]
        )

    def __str__(self):
        return f"DM {self.participant_one_id} - {self.participant_two_id}"


class GroupConversation(models.Model):
    """
    HR-created group conversation.
    The HR creator must also receive an active GroupMembership.
    """

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name="staff_chat_groups",
    )

    name = models.CharField(max_length=120)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_staff_chat_groups",
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["business", "is_active"]),
        ]

    def __str__(self):
        return self.name


class GroupMembership(models.Model):
    """
    Membership history for staff and the HR group creator.
    Removing a member deactivates membership instead of deleting history.
    """

    group = models.ForeignKey(
        GroupConversation,
        on_delete=models.CASCADE,
        related_name="memberships",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_chat_memberships",
    )

    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_chat_members_added",
    )

    is_active = models.BooleanField(default=True)

    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["joined_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["group", "user"],
                condition=Q(is_active=True),
                name="chat_one_active_group_member",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["group", "is_active"]),
        ]

    def __str__(self):
        return f"{self.user_id} in {self.group_id}"


class Message(models.Model):
    """
    Persistent message belonging to exactly one DM or one group.
    Message authorization is also enforced by the service layer.
    """

    dm_conversation = models.ForeignKey(
        DMConversation,
        on_delete=models.CASCADE,
        related_name="messages",
        null=True,
        blank=True,
    )

    group_conversation = models.ForeignKey(
        GroupConversation,
        on_delete=models.CASCADE,
        related_name="messages",
        null=True,
        blank=True,
    )

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_chat_messages",
    )

    body = models.TextField(max_length=5000)

    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        dm_conversation__isnull=False,
                        group_conversation__isnull=True,
                    )
                    | Q(
                        dm_conversation__isnull=True,
                        group_conversation__isnull=False,
                    )
                ),
                name="chat_message_exactly_one_target",
            ),
        ]
        indexes = [
            models.Index(fields=["dm_conversation", "created_at"]),
            models.Index(fields=["group_conversation", "created_at"]),
        ]

    def clean(self):
        errors = {}

        if not self.body or not self.body.strip():
            errors["body"] = "Message cannot be empty."

        from staff_chat.permissions import (
            can_access_dm,
            can_access_group,
        )

        if self.dm_conversation_id and self.sender_id:
            if not can_access_dm(self.sender, self.dm_conversation):
                errors["sender"] = (
                    "Sender is not an eligible participant in this DM."
                )

        if self.group_conversation_id and self.sender_id:
            if not can_access_group(
                self.sender,
                self.group_conversation,
            ):
                errors["sender"] = (
                    "Sender is not an eligible member of this group."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Message {self.pk} by {self.sender_id}"


class MessageReadReceipt(models.Model):
    """Tracks when an individual participant reads a message."""

    message = models.ForeignKey(
        Message,
        on_delete=models.CASCADE,
        related_name="read_receipts",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_chat_read_receipts",
    )

    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["message", "user"],
                name="chat_unique_message_read_receipt",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "read_at"]),
        ]

    def __str__(self):
        return f"Read receipt: message {self.message_id}, user {self.user_id}"


class ChatAuditLog(models.Model):
    """
    Security audit records for HR monitoring and group management.
    Never store private message bodies in this audit table.
    """

    class Action(models.TextChoices):
        DM_MONITORED = "DM_MONITORED", "DM monitored"
        GROUP_CREATED = "GROUP_CREATED", "Group created"
        MEMBER_ADDED = "MEMBER_ADDED", "Member added"
        MEMBER_REMOVED = "MEMBER_REMOVED", "Member removed"

    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        related_name="staff_chat_audit_logs",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_chat_audit_actions",
    )

    action = models.CharField(
        max_length=30,
        choices=Action.choices,
    )

    dm_conversation = models.ForeignKey(
        DMConversation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )

    group_conversation = models.ForeignKey(
        GroupConversation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )

    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff_chat_audit_targets",
    )

    details = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["business", "-created_at"]),
            models.Index(fields=["actor", "-created_at"]),
            models.Index(fields=["action", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.action} by {self.actor_id}"


class ChatPresenceConnection(models.Model):
    """
    Tracks an individual active Staff Chat WebSocket connection.

    One employee can have multiple active connections, such as
    separate browser tabs or devices.

    Online status is derived from the employee's active connections
    and their recent heartbeat timestamps.
    """

    connection_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_chat_presence_connections",
    )

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name="staff_chat_presence_connections",
    )

    connected_at = models.DateTimeField(auto_now_add=True)

    last_heartbeat = models.DateTimeField(
        auto_now=True,
        db_index=True,
    )

    class Meta:
        ordering = ["-last_heartbeat"]
        indexes = [
            models.Index(
                fields=["business", "user"],
                name="chat_presence_business_user",
            ),
            models.Index(
                fields=["business", "last_heartbeat"],
                name="chat_presence_heartbeat",
            ),
        ]

    def __str__(self):
        return (
            f"Presence connection for user {self.user_id} "
            f"in business {self.business_id}"
        )

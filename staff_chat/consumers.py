
import uuid

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import close_old_connections

from core.models import Business

from staff_chat.models import (
    DMConversation,
    GroupConversation,
    Message,
)

from staff_chat.permissions import (
    can_access_dm,
    can_monitor_dm,
    can_access_group,
    is_active_staff_for_business,
    is_active_hr_for_business,
)

from staff_chat.services import (
    send_dm_message,
    send_group_message,
    mark_message_read,
    monitor_dm,
    register_presence_connection,
    heartbeat_presence_connection,
    unregister_presence_connection,
    cleanup_stale_presence_connections as cleanup_stale_presence_service,
    get_online_staff_ids,
)


def _serialize_message(message):
    """Convert a message and its read receipts into JSON-safe data."""

    receipts = [
        {
            "user_id": receipt.user_id,
            "read_at": receipt.read_at.isoformat(),
        }
        for receipt in message.read_receipts.all()
    ]

    sender_name = (
        message.sender.get_full_name()
        or message.sender.get_username()
    )

    return {
        "id": message.pk,
        "sender_id": message.sender_id,
        "sender_name": sender_name,
        "body": message.body,
        "created_at": message.created_at.isoformat(),
        "read_receipts": receipts,
    }


class BaseStaffChatConsumer(AsyncJsonWebsocketConsumer):
    """Shared functionality for authorized Staff Chat connections."""

    chat_type = None

    async def connect(self):
        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        if self.chat_type == "dm":
            self.conversation_id = self.scope["url_route"]["kwargs"][
                "conversation_id"
            ]
        else:
            self.conversation_id = self.scope["url_route"]["kwargs"][
                "group_id"
            ]

        connection_data = await self.get_connection_data(user.pk)

        if not connection_data:
            await self.close(code=4403)
            return

        self.read_only = connection_data["read_only"]
        self.business_id = connection_data["business_id"]

        self.group_name = self.get_channel_group_name()
        self.presence_group_name = (
            f"staff_chat_presence_{self.business_id}"
        )

        self.presence_connection_id = uuid.uuid4()
        self.presence_registered = False

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )

        await self.channel_layer.group_add(
            self.presence_group_name,
            self.channel_name,
        )

        await self.accept()

        # Only eligible STAFF accounts are tracked as online.
        # HR can receive presence updates but is not tracked.
        if user.role == "STAFF":
            try:
                became_online = await self.register_presence(
                    user.pk,
                    self.business_id,
                    self.presence_connection_id,
                )

            except PermissionDenied:
                await self.close(code=4403)
                return

            self.presence_registered = True

            await self.cleanup_and_broadcast_stale_presence()

            if became_online:
                await self.broadcast_presence(
                    user.pk,
                    True,
                )

        elif user.role == "HR":
            # HR can trigger stale cleanup but is never tracked.
            await self.cleanup_and_broadcast_stale_presence()

        await self.send_json({
            "type": "connection",
            "chat_type": self.chat_type,
            "read_only": self.read_only,
            "messages": connection_data["messages"],
        })

    async def disconnect(self, close_code):
        if getattr(self, "presence_registered", False):
            try:
                became_offline = await self.unregister_presence(
                    self.scope["user"].pk,
                    self.business_id,
                    self.presence_connection_id,
                )

                self.presence_registered = False

                if became_offline:
                    await self.broadcast_presence(
                        self.scope["user"].pk,
                        False,
                    )

            except Exception:
                # Always continue channel cleanup on disconnect.
                self.presence_registered = False

        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name,
            )

        if hasattr(self, "presence_group_name"):
            await self.channel_layer.group_discard(
                self.presence_group_name,
                self.channel_name,
            )

    def get_channel_group_name(self):
        if self.chat_type == "dm":
            return f"staff_chat_dm_{self.conversation_id}"

        return f"staff_chat_group_{self.conversation_id}"

    async def receive_json(self, content, **kwargs):
        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        if not isinstance(content, dict):
            await self.send_error("Invalid message format.")
            return

        # Revalidate access for every incoming operation.
        if not await self.check_current_access(user.pk):
            await self.close(code=4403)
            return

        action = content.get("type")

        if action == "heartbeat":
            await self.handle_heartbeat()

        elif action == "message":
            await self.handle_message(content)

        elif action == "read":
            await self.handle_read_receipt(content)

        else:
            await self.send_error("Unsupported chat action.")

    async def remove_presence_registration(self):
        """
        Remove the current connection from staff presence.

        An offline transition is broadcast only when this was
        the employee's final active connection.
        """

        if not getattr(self, "presence_registered", False):
            return

        user = self.scope.get("user")

        if not user or not user.pk:
            self.presence_registered = False
            return

        try:
            became_offline = await self.unregister_presence(
                user.pk,
                self.business_id,
                self.presence_connection_id,
            )
        finally:
            self.presence_registered = False

        if became_offline:
            await self.broadcast_presence(
                user.pk,
                False,
            )

    async def handle_heartbeat(self):
        user = self.scope["user"]

        # HR is not a tracked staff presence connection.
        if user.role != "STAFF":
            await self.send_json({
                "type": "heartbeat",
                "ok": True,
            })
            return

        await self.cleanup_and_broadcast_stale_presence()

        refreshed = await self.refresh_presence(
            user.pk,
            self.business_id,
            self.presence_connection_id,
        )

        if not refreshed:
            await self.remove_presence_registration()
            await self.close(code=4408)
            return

        await self.send_json({
            "type": "heartbeat",
            "ok": True,
        })

    async def handle_message(self, content):
        if self.read_only:
            await self.send_error(
                "This connection is read-only."
            )
            return

        body = content.get("body")

        if not isinstance(body, str):
            await self.send_error(
                "Message body must be text."
            )
            return

        try:
            message_data = await self.create_message(
                self.scope["user"].pk,
                body,
            )

        except (PermissionDenied, ValidationError) as exc:
            await self.send_error(str(exc))
            return

        await self.channel_layer.group_send(
            self.group_name,
            {
                "type": "chat.message",
                "message": message_data,
            },
        )

    async def handle_read_receipt(self, content):
        message_id = content.get("message_id")

        if (
            isinstance(message_id, bool)
            or not isinstance(message_id, int)
            or message_id <= 0
        ):
            await self.send_error(
                "A valid message ID is required."
            )
            return

        try:
            receipt_data = await self.create_read_receipt(
                self.scope["user"].pk,
                message_id,
            )

        except (PermissionDenied, ValidationError) as exc:
            await self.send_error(str(exc))
            return

        if receipt_data:
            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "chat.read_receipt",
                    "receipt": receipt_data,
                },
            )

    async def chat_message(self, event):
        if not await self.check_current_access(
            self.scope["user"].pk
        ):
            await self.close(code=4403)
            return

        await self.send_json({
            "type": "message",
            "message": event["message"],
        })

    async def chat_read_receipt(self, event):
        if not await self.check_current_access(
            self.scope["user"].pk
        ):
            await self.close(code=4403)
            return

        await self.send_json({
            "type": "read_receipt",
            "receipt": event["receipt"],
        })

    # -----------------------------------------------------
    # PRESENCE BROADCASTING AND STALE CLEANUP
    # -----------------------------------------------------

    async def cleanup_and_broadcast_stale_presence(self):
        """Clean stale connections and broadcast offline transitions."""

        offline_user_ids = await self.cleanup_stale_presence(
            self.business_id
        )

        for user_id in offline_user_ids:
            await self.broadcast_presence(
                user_id,
                False,
            )

    @database_sync_to_async
    def cleanup_stale_presence(self, business_id):
        close_old_connections()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not business:
            return []

        return cleanup_stale_presence_service(business)

    async def broadcast_presence(self, user_id, is_online):
        """
        Broadcast a transition to this business.

        Exclude the channel that initiated the transition because
        it already knows about its own connection state.
        """

        await self.channel_layer.group_send(
            self.presence_group_name,
            {
                "type": "presence.update",
                "user_id": user_id,
                "business_id": self.business_id,
                "is_online": is_online,
                "exclude_channel": self.channel_name,
            },
        )

    async def presence_update(self, event):
        """Deliver presence updates only to authorized viewers."""

        if event.get("exclude_channel") == self.channel_name:
            return

        # Reject malformed or cross-business events.
        if str(event.get("business_id")) != str(self.business_id):
            return

        user_id = event.get("user_id")
        is_online = event.get("is_online")

        if (
            isinstance(user_id, bool)
            or not isinstance(user_id, int)
            or not isinstance(is_online, bool)
        ):
            return

        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        if not await self.check_current_access(user.pk):
            await self.close(code=4403)
            return

        # Online events require current employee eligibility.
        # Offline events must still be delivered after deactivation.
        if is_online and not await self.check_presence_subject(
            user_id,
            self.business_id,
        ):
            return

        await self.send_json({
            "type": "presence",
            "user_id": user_id,
            "status": "online" if is_online else "offline",
        })

    # -----------------------------------------------------
    # GENERAL WEBSOCKET HELPERS
    # -----------------------------------------------------

    async def send_error(self, message):
        await self.send_json({
            "type": "error",
            "message": message,
        })

    # -----------------------------------------------------
    # DATABASE ACCESS AND AUTHORIZATION
    # -----------------------------------------------------

    @database_sync_to_async
    def check_current_access(self, user_id):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        if not user:
            return False

        if self.chat_type == "dm":
            conversation = DMConversation.objects.filter(
                pk=self.conversation_id,
            ).select_related("business").first()

            if not conversation:
                return False

            if self.read_only:
                return can_monitor_dm(user, conversation)

            return can_access_dm(user, conversation)

        conversation = GroupConversation.objects.filter(
            pk=self.conversation_id,
        ).select_related("business").first()

        if not conversation:
            return False

        return can_access_group(user, conversation)

    @database_sync_to_async
    def check_presence_subject(self, user_id, business_id):
        close_old_connections()

        User = get_user_model()

        return User.objects.filter(
            pk=user_id,
            is_active=True,
            role="STAFF",
            staff_profile__is_active_employee=True,
            staff_profile__department__is_active=True,
            staff_profile__department__business_id=business_id,
            staff_profile__department__business__is_active=True,
        ).exists()

    @database_sync_to_async
    def register_presence(
        self,
        user_id,
        business_id,
        connection_id,
    ):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not user or not business:
            raise PermissionDenied("Presence access denied.")

        return register_presence_connection(
            user,
            business,
            connection_id,
        )

    @database_sync_to_async
    def refresh_presence(
        self,
        user_id,
        business_id,
        connection_id,
    ):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not user or not business:
            return False

        return heartbeat_presence_connection(
            user,
            business,
            connection_id,
        )

    @database_sync_to_async
    def unregister_presence(
        self,
        user_id,
        business_id,
        connection_id,
    ):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
        ).first()

        if not user or not business:
            return False

        return unregister_presence_connection(
            user,
            business,
            connection_id,
        )

    @database_sync_to_async
    def get_connection_data(self, user_id):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        if not user:
            return None

        if self.chat_type == "dm":
            conversation = DMConversation.objects.filter(
                pk=self.conversation_id,
            ).select_related(
                "business",
                "participant_one",
                "participant_two",
            ).first()

            if not conversation:
                return None

            if user.role == "HR":
                if not can_monitor_dm(user, conversation):
                    return None

                # Records the HR monitoring audit event.
                messages = monitor_dm(user, conversation)

                read_only = True

            else:
                if not can_access_dm(user, conversation):
                    return None

                messages = conversation.messages.all()

                read_only = False

        else:
            conversation = GroupConversation.objects.filter(
                pk=self.conversation_id,
            ).select_related(
                "business",
                "created_by",
            ).first()

            if not conversation or not can_access_group(
                user,
                conversation,
            ):
                return None

            messages = conversation.messages.all()

            read_only = False

        # Load the latest 100 messages, then restore chronological order.
        messages = list(
            messages.select_related(
                "sender"
            ).prefetch_related(
                "read_receipts"
            ).order_by("-created_at", "-pk")[:100]
        )

        messages.reverse()

        return {
            "read_only": read_only,
            "business_id": conversation.business_id,
            "messages": [
                _serialize_message(message)
                for message in messages
            ],
        }

    @database_sync_to_async
    def create_message(self, user_id, body):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        if not user:
            raise PermissionDenied("Your account is not active.")

        if self.chat_type == "dm":
            conversation = DMConversation.objects.filter(
                pk=self.conversation_id,
            ).first()

            if not conversation:
                raise PermissionDenied(
                    "This conversation is no longer available."
                )

            message = send_dm_message(
                user,
                conversation,
                body,
            )

        else:
            conversation = GroupConversation.objects.filter(
                pk=self.conversation_id,
            ).first()

            if not conversation:
                raise PermissionDenied(
                    "This group is no longer available."
                )

            message = send_group_message(
                user,
                conversation,
                body,
            )

        message = Message.objects.select_related(
            "sender"
        ).prefetch_related(
            "read_receipts"
        ).get(pk=message.pk)

        return _serialize_message(message)

    @database_sync_to_async
    def create_read_receipt(self, user_id, message_id):
        close_old_connections()

        message = Message.objects.filter(
            pk=message_id,
        ).first()

        if not message:
            raise PermissionDenied("Message not found.")

        if self.chat_type == "dm":
            if message.dm_conversation_id != self.conversation_id:
                raise PermissionDenied(
                    "Message belongs to another conversation."
                )

        else:
            if message.group_conversation_id != self.conversation_id:
                raise PermissionDenied(
                    "Message belongs to another group."
                )

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        if not user:
            raise PermissionDenied("Your account is not active.")

        receipt = mark_message_read(user, message)

        if receipt is None:
            return None

        return {
            "message_id": message.pk,
            "user_id": receipt.user_id,
            "read_at": receipt.read_at.isoformat(),
        }


class StaffDMConsumer(BaseStaffChatConsumer):
    chat_type = "dm"


class StaffGroupConsumer(BaseStaffChatConsumer):
    chat_type = "group"


class StaffPresenceConsumer(AsyncJsonWebsocketConsumer):
    """
    Dedicated inbox-level presence connection.

    STAFF:
        Registers a unique presence connection and receives
        online/offline updates for eligible staff in their business.

    HR:
        Can monitor presence in an authorized business but is
        never registered as an online staff member.

    ADMIN, OWNER and CUSTOMER:
        Cannot connect.
    """

    async def connect(self):
        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        self.business_id = self.scope["url_route"]["kwargs"][
            "business_id"
        ]

        self.presence_group_name = (
            f"staff_chat_presence_{self.business_id}"
        )

        self.presence_connection_id = uuid.uuid4()
        self.presence_registered = False
        self.is_hr = False

        access = await self.get_presence_access(
            user.pk,
            self.business_id,
        )

        if not access:
            await self.close(code=4403)
            return

        self.is_hr = access["is_hr"]

        await self.channel_layer.group_add(
            self.presence_group_name,
            self.channel_name,
        )

        await self.accept()

        became_online = False

        # Register only STAFF accounts.
        if not self.is_hr:
            try:
                became_online = await self.register_connection(
                    user.pk,
                    self.business_id,
                    self.presence_connection_id,
                )
            except PermissionDenied:
                await self.close(code=4403)
                return

            # Registration may return False when another device
            # is already online. Confirm this connection exists.
            if not became_online and not await self.connection_exists(
                user.pk,
                self.business_id,
                self.presence_connection_id,
            ):
                await self.close(code=4408)
                return

            self.presence_registered = True

        await self.cleanup_and_broadcast_stale_presence()

        online_user_ids = await self.get_online_users(
            self.business_id
        )

        await self.send_json({
            "type": "presence_snapshot",
            "online_user_ids": online_user_ids,
        })

        # Other connections receive the online transition.
        # This connection already received its snapshot.
        if not self.is_hr and became_online:
            await self.broadcast_presence(
                user.pk,
                True,
            )

    async def disconnect(self, close_code):
        user = self.scope.get("user")

        if getattr(self, "presence_registered", False):
            try:
                became_offline = await self.unregister_connection(
                    user.pk,
                    self.business_id,
                    self.presence_connection_id,
                )

                self.presence_registered = False

                if became_offline:
                    await self.broadcast_presence(
                        user.pk,
                        False,
                    )

            except Exception:
                self.presence_registered = False

        if hasattr(self, "presence_group_name"):
            await self.channel_layer.group_discard(
                self.presence_group_name,
                self.channel_name,
            )

    async def remove_presence_registration(self):
        """
        Remove this connection when the employee loses eligibility.

        Broadcast offline only when this was their final connection.
        """

        if not getattr(self, "presence_registered", False):
            return

        user = self.scope.get("user")

        if not user or not user.pk:
            self.presence_registered = False
            return

        try:
            became_offline = await self.unregister_connection(
                user.pk,
                self.business_id,
                self.presence_connection_id,
            )
        finally:
            self.presence_registered = False

        if became_offline:
            await self.broadcast_presence(
                user.pk,
                False,
            )

    async def receive_json(self, content, **kwargs):
        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.remove_presence_registration()
            await self.close(code=4401)
            return

        if not isinstance(content, dict):
            await self.send_json({
                "type": "error",
                "message": "Invalid message format.",
            })
            return

        if content.get("type") != "heartbeat":
            await self.send_json({
                "type": "error",
                "message": "Unsupported presence action.",
            })
            return

        # Revalidate business access on every heartbeat.
        access = await self.get_presence_access(
            user.pk,
            self.business_id,
        )

        if not access or access["is_hr"] != self.is_hr:
            await self.remove_presence_registration()
            await self.close(code=4403)
            return

        await self.cleanup_and_broadcast_stale_presence()

        if not self.is_hr:
            refreshed = await self.refresh_connection(
                user.pk,
                self.business_id,
                self.presence_connection_id,
            )

            if not refreshed:
                await self.remove_presence_registration()
                await self.close(code=4408)
                return

        await self.send_json({
            "type": "heartbeat",
            "ok": True,
        })

    async def presence_update(self, event):
        """Deliver presence changes only to authorized business viewers."""

        if event.get("exclude_channel") == self.channel_name:
            return

        # Reject malformed or cross-business events.
        if str(event.get("business_id")) != str(self.business_id):
            return

        user_id = event.get("user_id")
        is_online = event.get("is_online")

        if (
            isinstance(user_id, bool)
            or not isinstance(user_id, int)
            or not isinstance(is_online, bool)
        ):
            return

        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        access = await self.get_presence_access(
            user.pk,
            self.business_id,
        )

        if not access or access["is_hr"] != self.is_hr:
            await self.close(code=4403)
            return

        # Do not discard offline events when an employee becomes inactive.
        if is_online and not await self.check_presence_subject(
            user_id,
            self.business_id,
        ):
            return

        await self.send_json({
            "type": "presence",
            "user_id": user_id,
            "status": "online" if is_online else "offline",
        })

    async def cleanup_and_broadcast_stale_presence(self):
        offline_user_ids = await self.cleanup_stale_connections(
            self.business_id
        )

        for user_id in offline_user_ids:
            await self.broadcast_presence(
                user_id,
                False,
            )

    async def broadcast_presence(self, user_id, is_online):
        await self.channel_layer.group_send(
            self.presence_group_name,
            {
                "type": "presence.update",
                "user_id": user_id,
                "business_id": self.business_id,
                "is_online": is_online,
                "exclude_channel": self.channel_name,
            },
        )

    # --------------------------------------------------
    # DATABASE OPERATIONS
    # --------------------------------------------------

    @database_sync_to_async
    def get_presence_access(self, user_id, business_id):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not user or not business:
            return None

        if user.role == "STAFF":
            if not is_active_staff_for_business(
                user,
                business,
            ):
                return None

            return {
                "is_hr": False,
            }

        if user.role == "HR":
            if not is_active_hr_for_business(
                user,
                business,
            ):
                return None

            return {
                "is_hr": True,
            }

        return None

    @database_sync_to_async
    def register_connection(
        self,
        user_id,
        business_id,
        connection_id,
    ):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not user or not business:
            raise PermissionDenied("Presence access denied.")

        if not is_active_staff_for_business(user, business):
            raise PermissionDenied("Presence access denied.")

        return register_presence_connection(
            user,
            business,
            connection_id,
        )

    @database_sync_to_async
    def connection_exists(
        self,
        user_id,
        business_id,
        connection_id,
    ):
        close_old_connections()

        from staff_chat.models import ChatPresenceConnection

        return ChatPresenceConnection.objects.filter(
            user_id=user_id,
            business_id=business_id,
            connection_id=connection_id,
        ).exists()

    @database_sync_to_async
    def refresh_connection(
        self,
        user_id,
        business_id,
        connection_id,
    ):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not user or not business:
            return False

        if not is_active_staff_for_business(user, business):
            return False

        return heartbeat_presence_connection(
            user,
            business,
            connection_id,
        )

    @database_sync_to_async
    def unregister_connection(
        self,
        user_id,
        business_id,
        connection_id,
    ):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
        ).first()

        if not user or not business:
            return False

        return unregister_presence_connection(
            user,
            business,
            connection_id,
        )

    @database_sync_to_async
    def cleanup_stale_connections(self, business_id):
        close_old_connections()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not business:
            return []

        return cleanup_stale_presence_service(business)

    @database_sync_to_async
    def get_online_users(self, business_id):
        close_old_connections()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not business:
            return []

        return get_online_staff_ids(business)

    @database_sync_to_async
    def check_presence_subject(self, user_id, business_id):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not user or not business:
            return False

        return is_active_staff_for_business(
            user,
            business,
        )

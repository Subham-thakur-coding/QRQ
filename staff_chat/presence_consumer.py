
import uuid

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import close_old_connections

from core.models import Business

from staff_chat.permissions import (
    is_active_staff_for_business,
    is_active_hr_for_business,
)

from staff_chat.services import (
    register_presence_connection,
    heartbeat_presence_connection,
    unregister_presence_connection,
    cleanup_stale_presence_connections,
    get_online_staff_ids,
)


class StaffPresenceConsumer(AsyncJsonWebsocketConsumer):
    """
    Business-scoped inbox presence connection.

    STAFF:
    - Can see eligible staff presence in their own business.
    - Is registered as online while this connection is active.
    - Must send periodic heartbeats.

    HR:
    - Can see eligible staff presence in an authorized business.
    - Is not registered as online staff.
    - Cannot send chat messages through this connection.

    ADMIN, OWNER and CUSTOMER:
    - Cannot connect.
    """

    async def connect(self):
        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        self.business_id = self.scope["url_route"]["kwargs"][
            "business_id"
        ]

        self.connection_id = uuid.uuid4()
        self.presence_registered = False
        self.became_online = False

        connection_data = await self.get_connection_data(user.pk)

        if not connection_data:
            await self.close(code=4403)
            return

        self.business_id = connection_data["business_id"]

        self.presence_group_name = (
            f"staff_chat_presence_{self.business_id}"
        )

        await self.channel_layer.group_add(
            self.presence_group_name,
            self.channel_name,
        )

        await self.accept()

        if user.role == "STAFF":
            try:
                self.became_online = await self.register_presence(
                    user.pk,
                    self.business_id,
                    self.connection_id,
                )

            except PermissionDenied:
                await self.close(code=4403)
                return

            self.presence_registered = True

        # STAFF and HR connections can trigger stale cleanup.
        await self.cleanup_and_broadcast_stale_presence()

        # Announce a new online transition only once, even when
        # the same staff member has multiple browser connections.
        if self.became_online:
            await self.broadcast_presence(
                user.pk,
                True,
            )

        # Send the current online staff list to the inbox.
        if not await self.check_current_access(user.pk):
            await self.close(code=4403)
            return

        online_user_ids = await self.get_online_staff(
            self.business_id
        )

        await self.send_json({
            "type": "presence_snapshot",
            "online_user_ids": online_user_ids,
        })

    async def disconnect(self, close_code):
        if getattr(self, "presence_registered", False):
            try:
                became_offline = await self.unregister_presence(
                    self.scope["user"].pk,
                    self.business_id,
                    self.connection_id,
                )

                if became_offline:
                    await self.broadcast_presence(
                        self.scope["user"].pk,
                        False,
                    )

            except Exception:
                # Continue channel cleanup even if database cleanup
                # fails during a disconnect.
                pass

        if hasattr(self, "presence_group_name"):
            await self.channel_layer.group_discard(
                self.presence_group_name,
                self.channel_name,
            )

    async def receive_json(self, content, **kwargs):
        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        if not isinstance(content, dict):
            await self.send_error("Invalid message format.")
            return

        if not await self.check_current_access(user.pk):
            await self.close(code=4403)
            return

        action = content.get("type")

        if action != "heartbeat":
            await self.send_error(
                "Unsupported presence action."
            )
            return

        await self.handle_heartbeat()

    async def handle_heartbeat(self):
        user = self.scope["user"]

        # Remove expired connections and broadcast confirmed
        # offline transitions before refreshing this connection.
        await self.cleanup_and_broadcast_stale_presence()

        if user.role == "STAFF":
            refreshed = await self.refresh_presence(
                user.pk,
                self.business_id,
                self.connection_id,
            )

            if not refreshed:
                self.presence_registered = False
                await self.close(code=4408)
                return

        # HR is authorized to view presence but is not tracked
        # as an online staff employee.
        await self.send_json({
            "type": "heartbeat",
            "ok": True,
        })

    # -----------------------------------------------------
    # PRESENCE BROADCASTING
    # -----------------------------------------------------

    async def cleanup_and_broadcast_stale_presence(self):
        offline_user_ids = await self.cleanup_stale_presence(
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
                "is_online": is_online,
            },
        )

    async def presence_update(self, event):
        user = self.scope.get("user")

        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        if not await self.check_current_access(user.pk):
            await self.close(code=4403)
            return

        if not await self.check_presence_subject(
            event["user_id"],
            self.business_id,
        ):
            return

        await self.send_json({
            "type": "presence",
            "user_id": event["user_id"],
            "status": (
                "online"
                if event["is_online"]
                else "offline"
            ),
        })

    async def send_error(self, message):
        await self.send_json({
            "type": "error",
            "message": message,
        })

    # -----------------------------------------------------
    # DATABASE AND AUTHORIZATION
    # -----------------------------------------------------

    @database_sync_to_async
    def get_connection_data(self, user_id):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=self.business_id,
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

        elif user.role == "HR":
            if not is_active_hr_for_business(
                user,
                business,
            ):
                return None

        else:
            return None

        return {
            "business_id": business.pk,
        }

    @database_sync_to_async
    def check_current_access(self, user_id):
        close_old_connections()

        User = get_user_model()

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        business = Business.objects.filter(
            pk=self.business_id,
            is_active=True,
        ).first()

        if not user or not business:
            return False

        if user.role == "STAFF":
            return is_active_staff_for_business(
                user,
                business,
            )

        if user.role == "HR":
            return is_active_hr_for_business(
                user,
                business,
            )

        return False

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
            raise PermissionDenied(
                "Presence access denied."
            )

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
    def cleanup_stale_presence(self, business_id):
        close_old_connections()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not business:
            return []

        return cleanup_stale_presence_connections(
            business
        )

    @database_sync_to_async
    def get_online_staff(self, business_id):
        close_old_connections()

        business = Business.objects.filter(
            pk=business_id,
            is_active=True,
        ).first()

        if not business:
            return []

        return get_online_staff_ids(business)

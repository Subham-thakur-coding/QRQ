
from channels.db import database_sync_to_async
from asgiref.sync import async_to_sync

from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator

from django.contrib.auth.models import AnonymousUser
from django.test import TransactionTestCase, override_settings

from staff_chat.models import (
    ChatAuditLog,
    Message,
    MessageReadReceipt,
)

from staff_chat.services import (
    get_or_create_dm,
    create_group,
    add_group_member,
    remove_group_member,
    send_dm_message,
)

from staff_chat.routing import websocket_urlpatterns

from staff_chat.tests import StaffChatTestDataMixin


class TestUserMiddleware:
    """Inject a test user into the WebSocket scope."""

    def __init__(self, application, user):
        self.application = application
        self.user = user

    async def __call__(self, scope, receive, send):
        scope = dict(scope)
        scope["user"] = self.user

        await self.application(
            scope,
            receive,
            send,
        )


async def receive_non_presence_event(communicator):
    """
    Receive the next non-presence WebSocket event.

    Presence notifications can arrive asynchronously while
    tests are checking messages, read receipts or errors.

    Dedicated presence tests should use receive_json_from()
    directly so they can verify presence notifications.
    """

    while True:
        response = await communicator.receive_json_from(
            timeout=5
        )

        if response.get("type") == "presence":
            continue

        return response


@override_settings(
    CHANNEL_LAYERS={
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        },
    }
)
class StaffChatWebSocketTests(
    StaffChatTestDataMixin,
    TransactionTestCase,
):
    """Integration tests for Staff Chat WebSocket connections."""

    def setUp(self):
        # TransactionTestCase does not automatically run setUpTestData().
        type(self).setUpTestData()

        self.dm = get_or_create_dm(
            self.staff_one,
            self.staff_two,
        )

        self.group = create_group(
            self.hr,
            self.business,
            "WebSocket Test Group",
        )

        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        add_group_member(
            self.hr,
            self.group,
            self.staff_two,
        )

    def application_for(self, user):
        application = URLRouter(
            websocket_urlpatterns
        )

        return TestUserMiddleware(
            application,
            user,
        )

    # --------------------------------------------------
    # DM CONNECTION
    # --------------------------------------------------

    def test_staff_can_connect_to_dm(self):
        async_to_sync(
            self._test_staff_can_connect_to_dm
        )()

    async def _test_staff_can_connect_to_dm(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        connected, _ = await communicator.connect()

        self.assertTrue(connected)

        response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(response["type"], "connection")
        self.assertEqual(response["chat_type"], "dm")
        self.assertFalse(response["read_only"])
        self.assertEqual(response["messages"], [])

        await communicator.disconnect()


    def test_dm_socket_is_closed_on_heartbeat_after_other_participant_is_deactivated(self):
        async_to_sync(
            self._test_dm_socket_is_closed_on_heartbeat_after_other_participant_is_deactivated
        )()

        self.assertFalse(
            Message.objects.filter(
                dm_conversation=self.dm,
                sender=self.staff_one,
            ).exists()
        )

    async def _test_dm_socket_is_closed_on_heartbeat_after_other_participant_is_deactivated(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        connected, _ = await communicator.connect()

        self.assertTrue(connected)

        initial_response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(
            initial_response["type"],
            "connection",
        )

        # Deactivate the other DM participant while this socket remains open.
        await database_sync_to_async(
            type(self.staff_two).objects.filter(
                pk=self.staff_two.pk
            ).update
        )(is_active=False)

        # The next heartbeat must trigger permission revalidation.
        await communicator.send_json_to({
            "type": "heartbeat",
        })

        response = await communicator.receive_output()

        self.assertEqual(
            response["type"],
            "websocket.close",
        )

        self.assertEqual(
            response["code"],
            4403,
        )

    # --------------------------------------------------
    # DM MESSAGE DELIVERY
    # --------------------------------------------------

    def test_dm_message_reaches_both_participants(self):
        async_to_sync(
            self._test_dm_message_reaches_both_participants
        )()

        self.assertEqual(
            Message.objects.filter(
                dm_conversation=self.dm,
            ).count(),
            1,
        )

    async def _test_dm_message_reaches_both_participants(self):
        first = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        second = WebsocketCommunicator(
            self.application_for(self.staff_two),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        first_connected, _ = await first.connect()
        second_connected, _ = await second.connect()

        self.assertTrue(first_connected)
        self.assertTrue(second_connected)

        await receive_non_presence_event(first)
        await receive_non_presence_event(second)

        await first.send_json_to({
            "type": "message",
            "body": "Hello from Staff One!",
        })

        first_response = await receive_non_presence_event(first)
        second_response = await receive_non_presence_event(second)

        self.assertEqual(first_response["type"], "message")
        self.assertEqual(second_response["type"], "message")

        self.assertEqual(
            first_response["message"]["body"],
            "Hello from Staff One!",
        )

        self.assertEqual(
            second_response["message"]["body"],
            "Hello from Staff One!",
        )

        await first.disconnect()
        await second.disconnect()

    # --------------------------------------------------
    # HR DM MONITORING
    # --------------------------------------------------

    def test_hr_can_monitor_dm_in_read_only_mode(self):
        async_to_sync(
            self._test_hr_can_monitor_dm_in_read_only_mode
        )()

        self.assertTrue(
            ChatAuditLog.objects.filter(
                actor=self.hr,
                dm_conversation=self.dm,
                action=ChatAuditLog.Action.DM_MONITORED,
            ).exists()
        )

        self.assertFalse(
            Message.objects.filter(
                dm_conversation=self.dm,
            ).exists()
        )

    async def _test_hr_can_monitor_dm_in_read_only_mode(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.hr),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        connected, _ = await communicator.connect()

        self.assertTrue(connected)

        response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(response["type"], "connection")
        self.assertTrue(response["read_only"])

        await communicator.send_json_to({
            "type": "message",
            "body": "HR must not send DM messages.",
        })

        error_response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(error_response["type"], "error")
        self.assertEqual(
            error_response["message"],
            "This connection is read-only.",
        )

        await communicator.disconnect()

    # --------------------------------------------------
    # GROUP MESSAGE DELIVERY
    # --------------------------------------------------

    def test_group_message_reaches_active_members(self):
        async_to_sync(
            self._test_group_message_reaches_active_members
        )()

        self.assertEqual(
            Message.objects.filter(
                group_conversation=self.group,
            ).count(),
            1,
        )

    async def _test_group_message_reaches_active_members(self):
        first = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        second = WebsocketCommunicator(
            self.application_for(self.staff_two),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        first_connected, _ = await first.connect()
        second_connected, _ = await second.connect()

        self.assertTrue(first_connected)
        self.assertTrue(second_connected)

        await receive_non_presence_event(first)
        await receive_non_presence_event(second)

        await first.send_json_to({
            "type": "message",
            "body": "Hello group members!",
        })

        first_response = await receive_non_presence_event(first)
        second_response = await receive_non_presence_event(second)

        self.assertEqual(first_response["type"], "message")
        self.assertEqual(second_response["type"], "message")

        self.assertEqual(
            first_response["message"]["body"],
            "Hello group members!",
        )

        self.assertEqual(
            second_response["message"]["body"],
            "Hello group members!",
        )

        await first.disconnect()
        await second.disconnect()

    # --------------------------------------------------
    # DM READ RECEIPTS
    # --------------------------------------------------

    def test_read_receipt_reaches_dm_participants(self):
        self.message = send_dm_message(
            self.staff_one,
            self.dm,
            "Please mark this message as read.",
        )

        async_to_sync(
            self._test_read_receipt_reaches_dm_participants
        )()

        self.assertTrue(
            MessageReadReceipt.objects.filter(
                message=self.message,
                user=self.staff_two,
            ).exists()
        )

    async def _test_read_receipt_reaches_dm_participants(self):
        first = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        second = WebsocketCommunicator(
            self.application_for(self.staff_two),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        first_connected, _ = await first.connect()
        second_connected, _ = await second.connect()

        self.assertTrue(first_connected)
        self.assertTrue(second_connected)

        first_initial = await receive_non_presence_event(first)
        second_initial = await receive_non_presence_event(second)

        self.assertEqual(len(first_initial["messages"]), 1)
        self.assertEqual(len(second_initial["messages"]), 1)

        await second.send_json_to({
            "type": "read",
            "message_id": self.message.pk,
        })

        first_response = await receive_non_presence_event(first)
        second_response = await receive_non_presence_event(second)

        self.assertEqual(first_response["type"], "read_receipt")
        self.assertEqual(second_response["type"], "read_receipt")

        self.assertEqual(
            first_response["receipt"]["message_id"],
            self.message.pk,
        )

        self.assertEqual(
            first_response["receipt"]["user_id"],
            self.staff_two.pk,
        )

        await first.disconnect()
        await second.disconnect()

    # --------------------------------------------------
    # ACCESS CONTROL
    # --------------------------------------------------

    def test_admin_cannot_connect_to_dm(self):
        async_to_sync(
            self._test_admin_cannot_connect_to_dm
        )()

    async def _test_admin_cannot_connect_to_dm(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.admin),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        connected, close_code = await communicator.connect()

        self.assertFalse(connected)
        self.assertEqual(close_code, 4403)

    def test_other_business_staff_cannot_connect_to_dm(self):
        async_to_sync(
            self._test_other_business_staff_cannot_connect_to_dm
        )()

    async def _test_other_business_staff_cannot_connect_to_dm(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.other_business_staff),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        connected, close_code = await communicator.connect()

        self.assertFalse(connected)
        self.assertEqual(close_code, 4403)

    def test_anonymous_user_cannot_connect_to_dm(self):
        async_to_sync(
            self._test_anonymous_user_cannot_connect_to_dm
        )()

    async def _test_anonymous_user_cannot_connect_to_dm(self):
        communicator = WebsocketCommunicator(
            self.application_for(AnonymousUser()),
            f"/ws/chat/dm/{self.dm.pk}/",
        )

        connected, close_code = await communicator.connect()

        self.assertFalse(connected)
        self.assertEqual(close_code, 4401)

    # --------------------------------------------------
    # GROUP WEBSOCKET SECURITY TESTS
    # --------------------------------------------------

    def test_hr_creator_can_connect_and_send_group_message(self):
        async_to_sync(
            self._test_hr_creator_can_connect_and_send_group_message
        )()

        self.assertEqual(
            Message.objects.filter(
                group_conversation=self.group,
                sender=self.hr,
            ).count(),
            1,
        )

    async def _test_hr_creator_can_connect_and_send_group_message(self):
        hr_communicator = WebsocketCommunicator(
            self.application_for(self.hr),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        staff_communicator = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        hr_connected, _ = await hr_communicator.connect()
        staff_connected, _ = await staff_communicator.connect()

        self.assertTrue(hr_connected)
        self.assertTrue(staff_connected)

        hr_initial = await receive_non_presence_event(
            hr_communicator
        )

        staff_initial = await receive_non_presence_event(
            staff_communicator
        )

        self.assertEqual(hr_initial["type"], "connection")
        self.assertFalse(hr_initial["read_only"])

        self.assertEqual(staff_initial["type"], "connection")

        await hr_communicator.send_json_to({
            "type": "message",
            "body": "Hello from HR!",
        })

        hr_response = await receive_non_presence_event(
            hr_communicator
        )

        staff_response = await receive_non_presence_event(
            staff_communicator
        )

        self.assertEqual(hr_response["type"], "message")
        self.assertEqual(staff_response["type"], "message")

        self.assertEqual(
            hr_response["message"]["body"],
            "Hello from HR!",
        )

        self.assertEqual(
            staff_response["message"]["body"],
            "Hello from HR!",
        )

        await hr_communicator.disconnect()
        await staff_communicator.disconnect()

    def test_admin_cannot_connect_to_group(self):
        async_to_sync(
            self._assert_group_connection_denied
        )(self.admin)

    def test_owner_cannot_connect_to_group(self):
        async_to_sync(
            self._assert_group_connection_denied
        )(self.owner)

    def test_customer_cannot_connect_to_group(self):
        async_to_sync(
            self._assert_group_connection_denied
        )(self.customer)

    def test_other_business_hr_cannot_connect_to_group(self):
        async_to_sync(
            self._assert_group_connection_denied
        )(self.other_hr)

    async def _assert_group_connection_denied(self, user):
        communicator = WebsocketCommunicator(
            self.application_for(user),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        connected, close_code = await communicator.connect()

        self.assertFalse(connected)
        self.assertEqual(close_code, 4403)

    def test_removed_staff_member_cannot_connect_to_group(self):
        remove_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        async_to_sync(
            self._test_removed_staff_member_cannot_connect_to_group
        )()

    async def _test_removed_staff_member_cannot_connect_to_group(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        connected, close_code = await communicator.connect()

        self.assertFalse(connected)
        self.assertEqual(close_code, 4403)

    # --------------------------------------------------
    # INVALID WEBSOCKET PAYLOAD TESTS
    # --------------------------------------------------

    def test_invalid_json_payload_is_rejected_safely(self):
        async_to_sync(
            self._test_invalid_json_payload_is_rejected_safely
        )()

    async def _test_invalid_json_payload_is_rejected_safely(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        connected, _ = await communicator.connect()

        self.assertTrue(connected)

        initial_response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(
            initial_response["type"],
            "connection",
        )

        await communicator.send_json_to([
            "invalid",
            "payload",
        ])

        response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(response["type"], "error")
        self.assertEqual(
            response["message"],
            "Invalid message format.",
        )

        await communicator.disconnect()

    def test_boolean_message_id_is_rejected(self):
        async_to_sync(
            self._test_boolean_message_id_is_rejected
        )()

    async def _test_boolean_message_id_is_rejected(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        connected, _ = await communicator.connect()

        self.assertTrue(connected)

        await receive_non_presence_event(communicator)

        await communicator.send_json_to({
            "type": "read",
            "message_id": True,
        })

        response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(response["type"], "error")
        self.assertEqual(
            response["message"],
            "A valid message ID is required.",
        )

        await communicator.disconnect()

    # --------------------------------------------------
    # REMOVED MEMBER CONNECTION SECURITY
    # --------------------------------------------------

    def test_removed_member_is_disconnected_before_sending_message(self):
        async_to_sync(
            self._test_removed_member_is_disconnected_before_sending_message
        )()

        # The removed member's attempted message must not be saved.
        self.assertFalse(
            Message.objects.filter(
                group_conversation=self.group,
                sender=self.staff_one,
            ).exists()
        )

    async def _test_removed_member_is_disconnected_before_sending_message(self):
        communicator = WebsocketCommunicator(
            self.application_for(self.staff_one),
            f"/ws/chat/groups/{self.group.pk}/",
        )

        connected, _ = await communicator.connect()

        self.assertTrue(connected)

        initial_response = await receive_non_presence_event(
            communicator
        )

        self.assertEqual(
            initial_response["type"],
            "connection",
        )

        # HR removes the staff member while their socket is connected.
        await database_sync_to_async(remove_group_member)(
            self.hr,
            self.group,
            self.staff_one,
        )

        # The removed member attempts to send another message.
        await communicator.send_json_to({
            "type": "message",
            "body": "This message must be rejected.",
        })

        # The consumer must close the connection with 4403.
        response = await communicator.receive_output()

        self.assertEqual(
            response["type"],
            "websocket.close",
        )

        self.assertEqual(
            response["code"],
            4403,
        )

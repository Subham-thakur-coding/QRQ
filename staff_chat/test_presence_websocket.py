
import uuid

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator

from django.contrib.auth.models import AnonymousUser
from django.test import TransactionTestCase, override_settings

from staff_chat.models import ChatPresenceConnection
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

        await self.application(scope, receive, send)


@override_settings(
    CHANNEL_LAYERS={
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        },
    }
)
class StaffPresenceWebSocketTests(
    StaffChatTestDataMixin,
    TransactionTestCase,
):
    """Integration tests for dedicated staff presence connections."""

    def setUp(self):
        super().setUp()

        type(self).setUpTestData()

        self.communicators = []

    def tearDown(self):
        # Disconnect only communicators whose applications are
        # still running. Rejected or already-closed sockets must
        # not be disconnected a second time.
        for communicator in self.communicators:
            application_future = getattr(
                communicator,
                "future",
                None,
            )

            if application_future is not None and application_future.done():
                continue

            try:
                async_to_sync(communicator.disconnect)()
            except BaseException:
                # Cleanup must not hide the actual test result.
                pass

        super().tearDown()

    def application_for(self, user):
        application = URLRouter(websocket_urlpatterns)

        return TestUserMiddleware(
            application,
            user,
        )

    def presence_url(self, business=None):
        business = business or self.business

        return f"/ws/chat/presence/{business.pk}/"

    async def connect_user(self, user, business=None):
        communicator = WebsocketCommunicator(
            self.application_for(user),
            self.presence_url(business),
        )

        self.communicators.append(communicator)

        connected, close_code = await communicator.connect()

        return communicator, connected, close_code

    async def receive_snapshot(self, communicator):
        response = await communicator.receive_json_from(
            timeout=5
        )

        self.assertEqual(
            response["type"],
            "presence_snapshot",
        )

        self.assertIn(
            "online_user_ids",
            response,
        )

        return response

    async def receive_presence_event(
        self,
        communicator,
        user_id,
        expected_status,
    ):
        """Ignore unrelated events until the requested transition arrives."""

        while True:
            response = await communicator.receive_json_from(
                timeout=5
            )

            if (
                response.get("type") == "presence"
                and response.get("user_id") == user_id
                and response.get("status") == expected_status
            ):
                return response

    def test_staff_can_connect_and_receive_presence_snapshot(self):
        async_to_sync(
            self._test_staff_can_connect_and_receive_presence_snapshot
        )()

    async def _test_staff_can_connect_and_receive_presence_snapshot(self):
        communicator, connected, _ = await self.connect_user(
            self.staff_one
        )

        self.assertTrue(connected)

        snapshot = await self.receive_snapshot(communicator)

        self.assertIn(
            self.staff_one.pk,
            snapshot["online_user_ids"],
        )

        self.assertTrue(
            await self.presence_connection_exists(
                self.staff_one.pk
            )
        )

        await communicator.disconnect()

    def test_hr_can_connect_without_becoming_online_staff(self):
        async_to_sync(
            self._test_hr_can_connect_without_becoming_online_staff
        )()

    async def _test_hr_can_connect_without_becoming_online_staff(self):
        communicator, connected, _ = await self.connect_user(
            self.hr
        )

        self.assertTrue(connected)

        snapshot = await self.receive_snapshot(communicator)

        self.assertNotIn(
            self.hr.pk,
            snapshot["online_user_ids"],
        )

        self.assertFalse(
            await self.user_has_presence_connection(
                self.hr.pk
            )
        )

        await communicator.disconnect()

    def test_admin_owner_and_customer_are_rejected(self):
        for user in (
            self.admin,
            self.owner,
            self.customer,
        ):
            with self.subTest(role=user.role):
                async_to_sync(
                    self._assert_connection_rejected
                )(user, 4403)

    def test_anonymous_user_is_rejected(self):
        async_to_sync(
            self._assert_connection_rejected
        )(AnonymousUser(), 4401)

    def test_other_business_staff_cannot_connect_to_wrong_business(self):
        async_to_sync(
            self._assert_connection_rejected
        )(
            self.other_business_staff,
            4403,
        )

    def test_other_business_hr_cannot_connect_to_this_business(self):
        async_to_sync(
            self._assert_connection_rejected
        )(
            self.other_hr,
            4403,
        )

    async def _assert_connection_rejected(
        self,
        user,
        expected_close_code,
    ):
        communicator = WebsocketCommunicator(
            self.application_for(user),
            self.presence_url(),
        )

        self.communicators.append(communicator)

        connected, close_code = await communicator.connect()

        self.assertFalse(connected)

        self.assertEqual(
            close_code,
            expected_close_code,
        )

    def test_heartbeat_keeps_staff_presence_connection_active(self):
        async_to_sync(
            self._test_heartbeat_keeps_staff_presence_connection_active
        )()

    async def _test_heartbeat_keeps_staff_presence_connection_active(self):
        communicator, connected, _ = await self.connect_user(
            self.staff_one
        )

        self.assertTrue(connected)

        await self.receive_snapshot(communicator)

        await communicator.send_json_to({
            "type": "heartbeat",
        })

        response = await communicator.receive_json_from(
            timeout=5
        )

        self.assertEqual(
            response["type"],
            "heartbeat",
        )

        self.assertTrue(response["ok"])

        self.assertTrue(
            await self.presence_connection_exists(
                self.staff_one.pk
            )
        )

        await communicator.disconnect()

    def test_multiple_connections_keep_staff_online_until_last_disconnect(self):
        async_to_sync(
            self._test_multiple_connections_keep_staff_online_until_last_disconnect
        )()

    async def _test_multiple_connections_keep_staff_online_until_last_disconnect(self):
        first, first_connected, _ = await self.connect_user(
            self.staff_one
        )

        self.assertTrue(first_connected)

        first_snapshot = await self.receive_snapshot(first)

        self.assertIn(
            self.staff_one.pk,
            first_snapshot["online_user_ids"],
        )

        second, second_connected, _ = await self.connect_user(
            self.staff_one
        )

        self.assertTrue(second_connected)

        second_snapshot = await self.receive_snapshot(second)

        self.assertIn(
            self.staff_one.pk,
            second_snapshot["online_user_ids"],
        )

        self.assertEqual(
            await self.presence_connection_count(
                self.staff_one.pk
            ),
            2,
        )

        await first.disconnect()

        # The remaining connection must keep this user online.
        self.assertIn(
            self.staff_one.pk,
            await self.get_online_ids(),
        )

        await second.disconnect()

        self.assertNotIn(
            self.staff_one.pk,
            await self.get_online_ids(),
        )

    def test_online_and_offline_events_are_broadcast_to_same_business(self):
        async_to_sync(
            self._test_online_and_offline_events_are_broadcast_to_same_business
        )()

    async def _test_online_and_offline_events_are_broadcast_to_same_business(self):
        watcher, watcher_connected, _ = await self.connect_user(
            self.staff_two
        )

        self.assertTrue(watcher_connected)

        await self.receive_snapshot(watcher)

        subject, subject_connected, _ = await self.connect_user(
            self.staff_one
        )

        self.assertTrue(subject_connected)

        await self.receive_snapshot(subject)

        online_event = await self.receive_presence_event(
            watcher,
            self.staff_one.pk,
            "online",
        )

        self.assertEqual(
            online_event["user_id"],
            self.staff_one.pk,
        )

        await subject.disconnect()

        offline_event = await self.receive_presence_event(
            watcher,
            self.staff_one.pk,
            "offline",
        )

        self.assertEqual(
            offline_event["user_id"],
            self.staff_one.pk,
        )

        await watcher.disconnect()

    def test_presence_is_isolated_between_businesses(self):
        async_to_sync(
            self._test_presence_is_isolated_between_businesses
        )()

    async def _test_presence_is_isolated_between_businesses(self):
        first, first_connected, _ = await self.connect_user(
            self.staff_one,
            self.business,
        )

        self.assertTrue(first_connected)

        await self.receive_snapshot(first)

        other, other_connected, _ = await self.connect_user(
            self.other_business_staff,
            self.other_business,
        )

        self.assertTrue(other_connected)

        other_snapshot = await self.receive_snapshot(other)

        self.assertNotIn(
            self.staff_one.pk,
            other_snapshot["online_user_ids"],
        )

        await first.disconnect()
        await other.disconnect()

    def test_inactive_staff_loses_presence_on_heartbeat(self):
        async_to_sync(
            self._test_inactive_staff_loses_presence_on_heartbeat
        )()

    async def _test_inactive_staff_loses_presence_on_heartbeat(self):
        communicator, connected, _ = await self.connect_user(
            self.staff_one
        )

        self.assertTrue(connected)

        await self.receive_snapshot(communicator)

        await self.save_user_active_state(
            self.staff_one.pk,
            False,
        )

        await communicator.send_json_to({
            "type": "heartbeat",
        })

        response = await communicator.receive_output(
            timeout=5
        )

        self.assertEqual(
            response["type"],
            "websocket.close",
        )

        self.assertEqual(
            response["code"],
            4403,
        )

        self.assertFalse(
            await self.presence_connection_exists(
                self.staff_one.pk
            )
        )

        self.assertNotIn(
            self.staff_one.pk,
            await self.get_online_ids(),
        )

    def test_deactivated_staff_broadcasts_offline_to_other_staff(self):
        async_to_sync(
            self._test_deactivated_staff_broadcasts_offline_to_other_staff
        )()

    async def _test_deactivated_staff_broadcasts_offline_to_other_staff(self):
        # Staff Two remains connected as the presence watcher.
        watcher, watcher_connected, _ = await self.connect_user(
            self.staff_two
        )

        self.assertTrue(watcher_connected)

        await self.receive_snapshot(watcher)

        # Staff One connects and becomes visible as online.
        subject, subject_connected, _ = await self.connect_user(
            self.staff_one
        )

        self.assertTrue(subject_connected)

        await self.receive_snapshot(subject)

        online_event = await self.receive_presence_event(
            watcher,
            self.staff_one.pk,
            "online",
        )

        self.assertEqual(
            online_event["status"],
            "online",
        )

        # Deactivate Staff One while the WebSocket is still connected.
        await self.save_user_active_state(
            self.staff_one.pk,
            False,
        )

        # The next heartbeat should reject the now-inactive employee.
        await subject.send_json_to({
            "type": "heartbeat",
        })

        close_response = await subject.receive_output(
            timeout=5
        )

        self.assertEqual(
            close_response["type"],
            "websocket.close",
        )

        self.assertEqual(
            close_response["code"],
            4403,
        )

        # The watcher must still receive the offline transition,
        # even though the subject is no longer an active employee.
        offline_event = await self.receive_presence_event(
            watcher,
            self.staff_one.pk,
            "offline",
        )

        self.assertEqual(
            offline_event["user_id"],
            self.staff_one.pk,
        )

        self.assertEqual(
            offline_event["status"],
            "offline",
        )

        self.assertFalse(
            await self.presence_connection_exists(
                self.staff_one.pk
            )
        )

        await watcher.disconnect()

    # --------------------------------------------------
    # ASYNC-SAFE DATABASE HELPERS
    # --------------------------------------------------

    @database_sync_to_async
    def presence_connection_exists(self, user_id):
        return ChatPresenceConnection.objects.filter(
            user_id=user_id,
            business=self.business,
        ).exists()

    @database_sync_to_async
    def user_has_presence_connection(self, user_id):
        return ChatPresenceConnection.objects.filter(
            user_id=user_id,
        ).exists()

    @database_sync_to_async
    def presence_connection_count(self, user_id):
        return ChatPresenceConnection.objects.filter(
            user_id=user_id,
            business=self.business,
        ).count()

    @database_sync_to_async
    def get_online_ids(self):
        from staff_chat.services import get_online_staff_ids

        return get_online_staff_ids(self.business)

    @database_sync_to_async
    def save_user_active_state(self, user_id, is_active):
        from django.contrib.auth import get_user_model

        User = get_user_model()

        User.objects.filter(pk=user_id).update(
            is_active=is_active
        )

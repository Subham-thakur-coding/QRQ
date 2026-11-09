
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Business, BusinessMembership
from departments.models import Department
from staff.models import StaffProfile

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
    can_access_dm,
    can_monitor_dm,
    can_access_group,
    can_manage_group,
)

from staff_chat.services import (
    get_or_create_dm,
    send_dm_message,
    create_group,
    add_group_member,
    remove_group_member,
    send_group_message,
    monitor_dm,
    mark_message_read,
    register_presence_connection,
    heartbeat_presence_connection,
    unregister_presence_connection,
    cleanup_stale_presence_connections,
    get_online_staff_ids,
    PRESENCE_HEARTBEAT_TIMEOUT,
)


User = get_user_model()


class StaffChatTestDataMixin:

    @classmethod
    def setUpTestData(cls):

        cls.business = Business.objects.create(
            name="Staff Chat Test Clinic",
        )

        cls.department = Department.objects.create(
            business=cls.business,
            name="General Medicine",
            code="CHAT-GEN",
        )

        cls.other_business = Business.objects.create(
            name="Other Chat Test Clinic",
        )

        cls.other_department = Department.objects.create(
            business=cls.other_business,
            name="General Medicine",
            code="CHAT-OTHER",
        )

        cls.staff_one = User.objects.create_user(
            username="chat_staff_one",
            email="chatstaff1@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.staff_two = User.objects.create_user(
            username="chat_staff_two",
            email="chatstaff2@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.other_business_staff = User.objects.create_user(
            username="chat_other_staff",
            email="chatstaff3@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.staff_one_profile = StaffProfile.objects.create(
            user=cls.staff_one,
            employee_id="CHAT-EMP-001",
            department=cls.department,
            designation="Receptionist",
        )

        cls.staff_two_profile = StaffProfile.objects.create(
            user=cls.staff_two,
            employee_id="CHAT-EMP-002",
            department=cls.department,
            designation="Assistant",
        )

        cls.other_staff_profile = StaffProfile.objects.create(
            user=cls.other_business_staff,
            employee_id="CHAT-EMP-003",
            department=cls.other_department,
            designation="Receptionist",
        )

        cls.hr = User.objects.create_user(
            username="chat_hr",
            email="chathr@test.com",
            password="TestPassword123!",
            role=User.Role.HR,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.hr,
            role=BusinessMembership.Role.HR,
            is_active=True,
        )

        cls.other_hr = User.objects.create_user(
            username="chat_other_hr",
            email="chatotherhr@test.com",
            password="TestPassword123!",
            role=User.Role.HR,
        )

        BusinessMembership.objects.create(
            business=cls.other_business,
            user=cls.other_hr,
            role=BusinessMembership.Role.HR,
            is_active=True,
        )

        cls.admin = User.objects.create_user(
            username="chat_admin",
            email="chatadmin@test.com",
            password="TestPassword123!",
            role=User.Role.ADMIN,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.admin,
            role=BusinessMembership.Role.ADMIN,
            is_active=True,
        )

        cls.owner = User.objects.create_user(
            username="chat_owner",
            email="chatowner@test.com",
            password="TestPassword123!",
            role=User.Role.OWNER,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

        cls.customer = User.objects.create_user(
            username="chat_customer",
            email="chatcustomer@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
        )


class DMConversationTests(StaffChatTestDataMixin, TestCase):

    def setUp(self):
        self.dm = get_or_create_dm(
            self.staff_one,
            self.staff_two,
        )

    def test_staff_can_create_dm_with_same_business_colleague(self):
        self.assertIsNotNone(self.dm.pk)

        self.assertEqual(
            self.dm.business_id,
            self.business.pk,
        )

        self.assertTrue(
            can_access_dm(self.staff_one, self.dm)
        )

        self.assertTrue(
            can_access_dm(self.staff_two, self.dm)
        )


    def test_dm_is_blocked_for_both_participants_when_one_account_is_deactivated(self):
        self.staff_two.is_active = False
        self.staff_two.save(update_fields=["is_active"])

        self.assertFalse(can_access_dm(self.staff_one, self.dm))
        self.assertFalse(can_access_dm(self.staff_two, self.dm))

        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.staff_one,
                self.dm,
                "This message must be rejected.",
            )

        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.staff_two,
                self.dm,
                "This message must also be rejected.",
            )

    def test_dm_is_blocked_for_both_participants_when_one_employee_is_deactivated(self):
        self.staff_two_profile.is_active_employee = False
        self.staff_two_profile.save(
            update_fields=["is_active_employee"]
        )

        self.assertFalse(can_access_dm(self.staff_one, self.dm))
        self.assertFalse(can_access_dm(self.staff_two, self.dm))

        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.staff_one,
                self.dm,
                "This message must be rejected.",
            )

        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.staff_two,
                self.dm,
                "This message must also be rejected.",
            )

    def test_dm_is_blocked_for_both_participants_when_department_is_deactivated(self):
        self.department.is_active = False
        self.department.save(update_fields=["is_active"])

        self.assertFalse(can_access_dm(self.staff_one, self.dm))
        self.assertFalse(can_access_dm(self.staff_two, self.dm))

        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.staff_one,
                self.dm,
                "This message must be rejected.",
            )

        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.staff_two,
                self.dm,
                "This message must also be rejected.",
            )

    def test_dm_participant_order_is_consistent(self):
        self.assertLess(
            self.dm.participant_one_id,
            self.dm.participant_two_id,
        )

        reverse_dm = get_or_create_dm(
            self.staff_two,
            self.staff_one,
        )

        self.assertEqual(self.dm.pk, reverse_dm.pk)

        self.assertEqual(
            DMConversation.objects.count(),
            1,
        )

    def test_staff_cannot_create_dm_with_other_business_staff(self):
        with self.assertRaises(PermissionDenied):
            get_or_create_dm(
                self.staff_one,
                self.other_business_staff,
            )

    def test_staff_cannot_create_dm_with_themselves(self):
        with self.assertRaises(ValidationError):
            get_or_create_dm(
                self.staff_one,
                self.staff_one,
            )

    def test_non_staff_cannot_create_dm(self):
        for user in (self.hr, self.admin, self.owner, self.customer):
            with self.subTest(role=user.role):
                with self.assertRaises(PermissionDenied):
                    get_or_create_dm(
                        user,
                        self.staff_one,
                    )

    def test_non_participant_staff_cannot_access_dm(self):
        self.assertFalse(
            can_access_dm(
                self.other_business_staff,
                self.dm,
            )
        )

    def test_admin_owner_and_customer_cannot_access_dm(self):
        for user in (self.admin, self.owner, self.customer, self.hr):
            with self.subTest(role=user.role):
                self.assertFalse(
                    can_access_dm(user, self.dm)
                )

    def test_hr_can_monitor_dm_without_becoming_participant(self):
        self.assertTrue(
            can_monitor_dm(self.hr, self.dm)
        )

        self.assertNotIn(
            self.hr.pk,
            [
                self.dm.participant_one_id,
                self.dm.participant_two_id,
            ],
        )

    def test_hr_from_another_business_cannot_monitor_dm(self):
        self.assertFalse(
            can_monitor_dm(self.other_hr, self.dm)
        )

    def test_admin_owner_and_customer_cannot_monitor_dm(self):
        for user in (self.admin, self.owner, self.customer):
            with self.subTest(role=user.role):
                self.assertFalse(
                    can_monitor_dm(user, self.dm)
                )

    def test_staff_can_send_dm_message(self):
        message = send_dm_message(
            self.staff_one,
            self.dm,
            "Hello colleague!",
        )

        self.assertEqual(message.sender, self.staff_one)
        self.assertEqual(message.body, "Hello colleague!")

        self.assertEqual(
            Message.objects.filter(
                dm_conversation=self.dm,
            ).count(),
            1,
        )

    def test_hr_cannot_send_dm_message(self):
        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.hr,
                self.dm,
                "HR should not send into a DM.",
            )

        self.assertFalse(
            Message.objects.filter(
                dm_conversation=self.dm,
            ).exists()
        )

    def test_non_participant_cannot_send_dm_message(self):
        with self.assertRaises(PermissionDenied):
            send_dm_message(
                self.other_business_staff,
                self.dm,
                "Unauthorized message",
            )

    def test_empty_dm_message_is_rejected(self):
        with self.assertRaises(ValidationError):
            send_dm_message(
                self.staff_one,
                self.dm,
                "   ",
            )

    def test_dm_message_over_5000_characters_is_rejected(self):
        with self.assertRaises(ValidationError):
            send_dm_message(
                self.staff_one,
                self.dm,
                "x" * 5001,
            )

    def test_hr_monitoring_creates_audit_record(self):
        messages = monitor_dm(
            self.hr,
            self.dm,
        )

        list(messages)

        audit = ChatAuditLog.objects.get(
            actor=self.hr,
            dm_conversation=self.dm,
            action=ChatAuditLog.Action.DM_MONITORED,
        )

        self.assertEqual(
            audit.details["access_type"],
            "read_only",
        )

    def test_admin_cannot_monitor_dm(self):
        with self.assertRaises(PermissionDenied):
            monitor_dm(self.admin, self.dm)

        self.assertFalse(
            ChatAuditLog.objects.filter(
                actor=self.admin,
                action=ChatAuditLog.Action.DM_MONITORED,
            ).exists()
        )


class StaffChatGroupTests(StaffChatTestDataMixin, TestCase):

    def setUp(self):
        self.group = create_group(
            self.hr,
            self.business,
            "Reception Team",
        )

    def test_hr_can_create_group(self):
        self.assertEqual(
            self.group.created_by,
            self.hr,
        )

        self.assertTrue(self.group.is_active)

    def test_hr_is_automatically_added_to_group(self):
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group,
                user=self.hr,
                is_active=True,
            ).exists()
        )

        self.assertTrue(
            can_access_group(self.hr, self.group)
        )

    def test_group_creation_creates_audit_record(self):
        self.assertTrue(
            ChatAuditLog.objects.filter(
                actor=self.hr,
                group_conversation=self.group,
                action=ChatAuditLog.Action.GROUP_CREATED,
            ).exists()
        )

    def test_staff_cannot_create_group(self):
        with self.assertRaises(PermissionDenied):
            create_group(
                self.staff_one,
                self.business,
                "Unauthorized Group",
            )

    def test_admin_owner_and_customer_cannot_create_group(self):
        for user in (self.admin, self.owner, self.customer):
            with self.subTest(role=user.role):
                with self.assertRaises(PermissionDenied):
                    create_group(
                        user,
                        self.business,
                        "Unauthorized Group",
                    )

    def test_hr_cannot_create_group_for_another_business(self):
        with self.assertRaises(PermissionDenied):
            create_group(
                self.hr,
                self.other_business,
                "Wrong Business Group",
            )

    def test_hr_can_add_same_business_staff(self):
        membership = add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        self.assertTrue(membership.is_active)

        self.assertTrue(
            can_access_group(
                self.staff_one,
                self.group,
            )
        )

    def test_hr_cannot_add_staff_from_another_business(self):
        with self.assertRaises(PermissionDenied):
            add_group_member(
                self.hr,
                self.group,
                self.other_business_staff,
            )

    def test_staff_cannot_manage_group_members(self):
        with self.assertRaises(PermissionDenied):
            add_group_member(
                self.staff_one,
                self.group,
                self.staff_two,
            )

    def test_admin_and_owner_cannot_manage_groups(self):
        for user in (self.admin, self.owner, self.customer):
            with self.subTest(role=user.role):
                self.assertFalse(
                    can_manage_group(user, self.group)
                )

    def test_staff_without_membership_cannot_access_group(self):
        self.assertFalse(
            can_access_group(
                self.staff_one,
                self.group,
            )
        )

    def test_group_member_can_send_message(self):
        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        message = send_group_message(
            self.staff_one,
            self.group,
            "Hello group!",
        )

        self.assertEqual(message.sender, self.staff_one)
        self.assertEqual(message.body, "Hello group!")

    def test_hr_creator_can_send_group_message(self):
        message = send_group_message(
            self.hr,
            self.group,
            "Welcome to the team!",
        )

        self.assertEqual(message.sender, self.hr)

    def test_non_member_cannot_send_group_message(self):
        with self.assertRaises(PermissionDenied):
            send_group_message(
                self.staff_one,
                self.group,
                "Unauthorized",
            )

    def test_hr_can_remove_staff_member(self):
        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        membership = remove_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        self.assertFalse(membership.is_active)
        self.assertIsNotNone(membership.left_at)

        self.assertFalse(
            can_access_group(
                self.staff_one,
                self.group,
            )
        )

    def test_removed_member_cannot_send_messages(self):
        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        remove_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        with self.assertRaises(PermissionDenied):
            send_group_message(
                self.staff_one,
                self.group,
                "I am no longer a member.",
            )

    def test_hr_creator_cannot_remove_themselves(self):
        with self.assertRaises(ValidationError):
            remove_group_member(
                self.hr,
                self.group,
                self.hr,
            )

    def test_member_addition_creates_audit_record(self):
        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        self.assertTrue(
            ChatAuditLog.objects.filter(
                actor=self.hr,
                target_user=self.staff_one,
                action=ChatAuditLog.Action.MEMBER_ADDED,
            ).exists()
        )

    def test_member_removal_creates_audit_record(self):
        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        remove_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

        self.assertTrue(
            ChatAuditLog.objects.filter(
                actor=self.hr,
                target_user=self.staff_one,
                action=ChatAuditLog.Action.MEMBER_REMOVED,
            ).exists()
        )


class StaffChatReadReceiptTests(StaffChatTestDataMixin, TestCase):

    def setUp(self):
        self.dm = get_or_create_dm(
            self.staff_one,
            self.staff_two,
        )

        self.message = send_dm_message(
            self.staff_one,
            self.dm,
            "Read receipt test",
        )

    def test_dm_recipient_can_mark_message_as_read(self):
        receipt = mark_message_read(
            self.staff_two,
            self.message,
        )

        self.assertIsNotNone(receipt)

        self.assertTrue(
            MessageReadReceipt.objects.filter(
                message=self.message,
                user=self.staff_two,
            ).exists()
        )

    def test_sender_does_not_create_own_read_receipt(self):
        receipt = mark_message_read(
            self.staff_one,
            self.message,
        )

        self.assertIsNone(receipt)

        self.assertFalse(
            MessageReadReceipt.objects.filter(
                message=self.message,
                user=self.staff_one,
            ).exists()
        )

    def test_non_participant_cannot_mark_message_as_read(self):
        with self.assertRaises(PermissionDenied):
            mark_message_read(
                self.other_business_staff,
                self.message,
            )

    def test_duplicate_read_receipt_is_not_created(self):
        first = mark_message_read(
            self.staff_two,
            self.message,
        )

        second = mark_message_read(
            self.staff_two,
            self.message,
        )

        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            MessageReadReceipt.objects.filter(
                message=self.message,
                user=self.staff_two,
            ).count(),
            1,
        )


class StaffChatInactiveAccessTests(StaffChatTestDataMixin, TestCase):
    """Security tests for inactive accounts and revoked business access."""

    def test_inactive_staff_account_cannot_create_dm(self):
        self.staff_one.is_active = False
        self.staff_one.save(update_fields=["is_active"])

        with self.assertRaises(PermissionDenied):
            get_or_create_dm(self.staff_one, self.staff_two)

    def test_inactive_employee_cannot_create_dm(self):
        self.staff_one_profile.is_active_employee = False
        self.staff_one_profile.save(update_fields=["is_active_employee"])

        with self.assertRaises(PermissionDenied):
            get_or_create_dm(self.staff_one, self.staff_two)

    def test_inactive_department_blocks_staff_chat(self):
        self.department.is_active = False
        self.department.save(update_fields=["is_active"])

        with self.assertRaises(PermissionDenied):
            get_or_create_dm(self.staff_one, self.staff_two)

    def test_inactive_business_blocks_staff_chat(self):
        self.business.is_active = False
        self.business.save(update_fields=["is_active"])

        with self.assertRaises(PermissionDenied):
            get_or_create_dm(self.staff_one, self.staff_two)

    def test_inactive_hr_account_cannot_monitor_dm(self):
        dm = get_or_create_dm(self.staff_one, self.staff_two)

        self.hr.is_active = False
        self.hr.save(update_fields=["is_active"])

        self.assertFalse(can_monitor_dm(self.hr, dm))

        with self.assertRaises(PermissionDenied):
            monitor_dm(self.hr, dm)

    def test_inactive_hr_membership_cannot_monitor_dm(self):
        dm = get_or_create_dm(self.staff_one, self.staff_two)

        membership = BusinessMembership.objects.get(
            business=self.business,
            user=self.hr,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])

        self.assertFalse(can_monitor_dm(self.hr, dm))

        with self.assertRaises(PermissionDenied):
            monitor_dm(self.hr, dm)

    def test_hr_with_wrong_membership_role_cannot_monitor_dm(self):
        dm = get_or_create_dm(self.staff_one, self.staff_two)

        membership = BusinessMembership.objects.get(
            business=self.business,
            user=self.hr,
        )
        membership.role = BusinessMembership.Role.ADMIN
        membership.save(update_fields=["role"])

        self.assertFalse(can_monitor_dm(self.hr, dm))

        with self.assertRaises(PermissionDenied):
            monitor_dm(self.hr, dm)

    def test_inactive_hr_membership_cannot_create_group(self):
        membership = BusinessMembership.objects.get(
            business=self.business,
            user=self.hr,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])

        with self.assertRaises(PermissionDenied):
            create_group(self.hr, self.business, "Unauthorized Group")

    def test_inactive_hr_membership_cannot_manage_existing_group(self):
        group = create_group(
            self.hr,
            self.business,
            "HR Security Test Group",
        )

        membership = BusinessMembership.objects.get(
            business=self.business,
            user=self.hr,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])

        self.assertFalse(can_access_group(self.hr, group))
        self.assertFalse(can_manage_group(self.hr, group))

        with self.assertRaises(PermissionDenied):
            add_group_member(self.hr, group, self.staff_one)


class StaffChatInactiveGroupTests(StaffChatTestDataMixin, TestCase):
    """Security tests for inactive groups."""

    def setUp(self):
        self.group = create_group(
            self.hr,
            self.business,
            "Inactive Group Test",
        )

        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

    def test_inactive_group_blocks_staff_access(self):
        self.group.is_active = False
        self.group.save(update_fields=["is_active"])

        self.assertFalse(
            can_access_group(self.staff_one, self.group)
        )

    def test_inactive_group_blocks_hr_access(self):
        self.group.is_active = False
        self.group.save(update_fields=["is_active"])

        self.assertFalse(
            can_access_group(self.hr, self.group)
        )

    def test_inactive_group_blocks_group_management(self):
        self.group.is_active = False
        self.group.save(update_fields=["is_active"])

        self.assertFalse(
            can_manage_group(self.hr, self.group)
        )

        with self.assertRaises(PermissionDenied):
            add_group_member(
                self.hr,
                self.group,
                self.staff_two,
            )

    def test_inactive_group_rejects_new_messages(self):
        self.group.is_active = False
        self.group.save(update_fields=["is_active"])

        with self.assertRaises(PermissionDenied):
            send_group_message(
                self.staff_one,
                self.group,
                "This message must be rejected.",
            )


class StaffChatAdditionalReadReceiptTests(StaffChatTestDataMixin, TestCase):
    """Additional read receipt authorization tests."""

    def setUp(self):
        self.dm = get_or_create_dm(
            self.staff_one,
            self.staff_two,
        )

        self.message = send_dm_message(
            self.staff_one,
            self.dm,
            "Private message for read receipt testing.",
        )

    def test_hr_cannot_create_dm_read_receipt(self):
        with self.assertRaises(PermissionDenied):
            mark_message_read(self.hr, self.message)

        self.assertFalse(
            MessageReadReceipt.objects.filter(
                message=self.message,
                user=self.hr,
            ).exists()
        )

    def test_removed_group_member_cannot_create_read_receipt(self):
        group = create_group(
            self.hr,
            self.business,
            "Read Receipt Security Group",
        )

        add_group_member(self.hr, group, self.staff_one)

        group_message = send_group_message(
            self.hr,
            group,
            "Group read receipt test.",
        )

        remove_group_member(self.hr, group, self.staff_one)

        with self.assertRaises(PermissionDenied):
            mark_message_read(self.staff_one, group_message)

        self.assertFalse(
            MessageReadReceipt.objects.filter(
                message=group_message,
                user=self.staff_one,
            ).exists()
        )


class StaffChatAuditPrivacyTests(StaffChatTestDataMixin, TestCase):
    """Audit records must never contain private DM message bodies."""

    def test_dm_monitoring_audit_does_not_store_message_body(self):
        dm = get_or_create_dm(self.staff_one, self.staff_two)

        private_body = "CONFIDENTIAL_PRIVATE_STAFF_MESSAGE_92841"

        send_dm_message(
            self.staff_one,
            dm,
            private_body,
        )

        list(monitor_dm(self.hr, dm))

        audit = ChatAuditLog.objects.get(
            actor=self.hr,
            dm_conversation=dm,
            action=ChatAuditLog.Action.DM_MONITORED,
        )

        self.assertNotIn(private_body, str(audit.details))


class StaffChatViewAccessTests(StaffChatTestDataMixin, TestCase):
    """HTTP view access and business isolation tests."""

    def setUp(self):
        self.dm = get_or_create_dm(
            self.staff_one,
            self.staff_two,
        )

        self.group = create_group(
            self.hr,
            self.business,
            "View Access Test Group",
        )

        add_group_member(
            self.hr,
            self.group,
            self.staff_one,
        )

    def login_as(self, user):
        self.client.force_login(user)

    def test_staff_can_open_chat_inbox(self):
        self.login_as(self.staff_one)

        response = self.client.get(
            reverse("staff_chat:inbox")
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "staff_chat/inbox.html")

    def test_hr_can_open_chat_inbox(self):
        self.login_as(self.hr)

        response = self.client.get(
            reverse("staff_chat:inbox")
        )

        self.assertEqual(response.status_code, 200)

    def test_admin_owner_and_customer_cannot_open_chat_inbox(self):
        for user in (self.admin, self.owner, self.customer):
            with self.subTest(role=user.role):
                self.login_as(user)

                response = self.client.get(
                    reverse("staff_chat:inbox")
                )

                self.assertEqual(response.status_code, 403)

    def test_dm_participant_can_open_conversation(self):
        self.login_as(self.staff_one)

        response = self.client.get(
            reverse(
                "staff_chat:dm_conversation",
                args=[self.dm.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "staff_chat/dm_conversation.html",
        )

    def test_nonparticipant_cannot_open_dm(self):
        self.login_as(self.other_business_staff)

        response = self.client.get(
            reverse(
                "staff_chat:dm_conversation",
                args=[self.dm.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_open_dm_participant_page(self):
        self.login_as(self.hr)

        response = self.client.get(
            reverse(
                "staff_chat:dm_conversation",
                args=[self.dm.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_can_open_monitoring_dashboard(self):
        self.login_as(self.hr)

        response = self.client.get(
            reverse("staff_chat:monitoring_dashboard")
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "staff_chat/monitoring_dashboard.html",
        )

    def test_staff_cannot_open_monitoring_dashboard(self):
        self.login_as(self.staff_one)

        response = self.client.get(
            reverse("staff_chat:monitoring_dashboard")
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_can_monitor_dm_and_access_is_audited(self):
        self.login_as(self.hr)

        response = self.client.get(
            reverse(
                "staff_chat:monitor_dm",
                args=[self.dm.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "staff_chat/monitor_dm.html",
        )

        self.assertTrue(
            ChatAuditLog.objects.filter(
                actor=self.hr,
                dm_conversation=self.dm,
                action=ChatAuditLog.Action.DM_MONITORED,
            ).exists()
        )

    def test_other_business_hr_cannot_monitor_dm(self):
        self.login_as(self.other_hr)

        response = self.client.get(
            reverse(
                "staff_chat:monitor_dm",
                args=[self.dm.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_group_member_can_open_group(self):
        self.login_as(self.staff_one)

        response = self.client.get(
            reverse(
                "staff_chat:group_conversation",
                args=[self.group.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "staff_chat/group_conversation.html",
        )

    def test_nonmember_cannot_open_group(self):
        self.login_as(self.staff_two)

        response = self.client.get(
            reverse(
                "staff_chat:group_conversation",
                args=[self.group.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_creator_can_open_group(self):
        self.login_as(self.hr)

        response = self.client.get(
            reverse(
                "staff_chat:group_conversation",
                args=[self.group.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_hr_can_open_create_group_page(self):
        self.login_as(self.hr)

        response = self.client.get(
            reverse("staff_chat:create_group")
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "staff_chat/create_group.html",
        )

    def test_staff_cannot_open_create_group_page(self):
        self.login_as(self.staff_one)

        response = self.client.get(
            reverse("staff_chat:create_group")
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_can_create_group_through_post(self):
        self.login_as(self.hr)

        response = self.client.post(
            reverse("staff_chat:create_group"),
            {
                "business_id": self.business.pk,
                "name": "New View Test Group",
            },
        )

        self.assertEqual(response.status_code, 302)

        group = GroupConversation.objects.get(
            business=self.business,
            name="New View Test Group",
        )

        self.assertTrue(
            GroupMembership.objects.filter(
                group=group,
                user=self.hr,
                is_active=True,
            ).exists()
        )

    def test_hr_can_add_staff_member_through_post(self):
        self.login_as(self.hr)

        response = self.client.post(
            reverse(
                "staff_chat:add_group_member",
                args=[self.group.pk],
            ),
            {
                "user_id": self.staff_two.pk,
            },
        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group,
                user=self.staff_two,
                is_active=True,
            ).exists()
        )

    def test_hr_can_remove_staff_member_through_post(self):
        self.login_as(self.hr)

        response = self.client.post(
            reverse(
                "staff_chat:remove_group_member",
                args=[self.group.pk, self.staff_one.pk],
            )
        )

        self.assertEqual(response.status_code, 302)

        self.assertFalse(
            GroupMembership.objects.filter(
                group=self.group,
                user=self.staff_one,
                is_active=True,
            ).exists()
        )

    def test_staff_cannot_add_group_members(self):
        self.login_as(self.staff_one)

        response = self.client.post(
            reverse(
                "staff_chat:add_group_member",
                args=[self.group.pk],
            ),
            {
                "user_id": self.staff_two.pk,
            },
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_and_owner_cannot_open_group_list(self):
        for user in (self.admin, self.owner, self.customer):
            with self.subTest(role=user.role):
                self.login_as(user)

                response = self.client.get(
                    reverse("staff_chat:group_list")
                )

                self.assertEqual(response.status_code, 403)


class StaffChatPresenceServiceTests(StaffChatTestDataMixin, TestCase):
    """Tests for database-backed staff online presence."""

    def create_connection(self, user, business=None, connection_id=None):
        return ChatPresenceConnection.objects.create(
            user=user,
            business=business or self.business,
            connection_id=connection_id or uuid.uuid4(),
        )

    def make_connection_stale(self, connection):
        stale_time = timezone.now() - timedelta(
            seconds=PRESENCE_HEARTBEAT_TIMEOUT + 30
        )

        ChatPresenceConnection.objects.filter(
            pk=connection.pk
        ).update(
            last_heartbeat=stale_time
        )

        connection.refresh_from_db()

    def test_first_connection_marks_staff_online(self):
        connection_id = uuid.uuid4()

        became_online = register_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        self.assertTrue(became_online)

        self.assertTrue(
            ChatPresenceConnection.objects.filter(
                user=self.staff_one,
                business=self.business,
                connection_id=connection_id,
            ).exists()
        )

        self.assertIn(
            self.staff_one.pk,
            get_online_staff_ids(self.business),
        )

    def test_multiple_connections_keep_staff_online(self):
        first_connection_id = uuid.uuid4()
        second_connection_id = uuid.uuid4()

        first_result = register_presence_connection(
            self.staff_one,
            self.business,
            first_connection_id,
        )

        second_result = register_presence_connection(
            self.staff_one,
            self.business,
            second_connection_id,
        )

        self.assertTrue(first_result)
        self.assertFalse(second_result)

        self.assertEqual(
            ChatPresenceConnection.objects.filter(
                user=self.staff_one,
                business=self.business,
            ).count(),
            2,
        )

    def test_closing_one_connection_does_not_mark_staff_offline(self):
        first_connection_id = uuid.uuid4()
        second_connection_id = uuid.uuid4()

        register_presence_connection(
            self.staff_one,
            self.business,
            first_connection_id,
        )

        register_presence_connection(
            self.staff_one,
            self.business,
            second_connection_id,
        )

        became_offline = unregister_presence_connection(
            self.staff_one,
            self.business,
            first_connection_id,
        )

        self.assertFalse(became_offline)

        self.assertIn(
            self.staff_one.pk,
            get_online_staff_ids(self.business),
        )

    def test_closing_last_connection_marks_staff_offline(self):
        connection_id = uuid.uuid4()

        register_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        became_offline = unregister_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        self.assertTrue(became_offline)

        self.assertNotIn(
            self.staff_one.pk,
            get_online_staff_ids(self.business),
        )

    def test_heartbeat_refreshes_existing_connection(self):
        connection_id = uuid.uuid4()

        register_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        connection = ChatPresenceConnection.objects.get(
            connection_id=connection_id,
        )

        old_heartbeat = timezone.now() - timedelta(seconds=10)

        ChatPresenceConnection.objects.filter(
            pk=connection.pk
        ).update(
            last_heartbeat=old_heartbeat
        )

        refreshed = heartbeat_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        self.assertTrue(refreshed)

        connection.refresh_from_db()

        self.assertGreater(
            connection.last_heartbeat,
            old_heartbeat,
        )

    def test_heartbeat_rejects_missing_connection(self):
        result = heartbeat_presence_connection(
            self.staff_one,
            self.business,
            uuid.uuid4(),
        )

        self.assertFalse(result)

    def test_expired_connection_is_removed_during_heartbeat(self):
        connection_id = uuid.uuid4()

        register_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        connection = ChatPresenceConnection.objects.get(
            connection_id=connection_id,
        )

        self.make_connection_stale(connection)

        result = heartbeat_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        self.assertFalse(result)

        self.assertFalse(
            ChatPresenceConnection.objects.filter(
                connection_id=connection_id,
            ).exists()
        )

    def test_stale_cleanup_returns_staff_who_became_offline(self):
        connection = self.create_connection(self.staff_one)

        self.make_connection_stale(connection)

        offline_user_ids = cleanup_stale_presence_connections(
            self.business
        )

        self.assertIn(
            self.staff_one.pk,
            offline_user_ids,
        )

        self.assertFalse(
            ChatPresenceConnection.objects.filter(
                user=self.staff_one,
                business=self.business,
            ).exists()
        )

    def test_stale_cleanup_does_not_mark_staff_offline_if_another_connection_is_active(self):
        stale_connection = self.create_connection(self.staff_one)

        active_connection = self.create_connection(self.staff_one)

        self.make_connection_stale(stale_connection)

        offline_user_ids = cleanup_stale_presence_connections(
            self.business
        )

        self.assertNotIn(
            self.staff_one.pk,
            offline_user_ids,
        )

        self.assertFalse(
            ChatPresenceConnection.objects.filter(
                pk=stale_connection.pk,
            ).exists()
        )

        self.assertTrue(
            ChatPresenceConnection.objects.filter(
                pk=active_connection.pk,
            ).exists()
        )

        self.assertIn(
            self.staff_one.pk,
            get_online_staff_ids(self.business),
        )

    def test_inactive_staff_account_cannot_register_presence(self):
        self.staff_one.is_active = False
        self.staff_one.save(update_fields=["is_active"])

        with self.assertRaises(PermissionDenied):
            register_presence_connection(
                self.staff_one,
                self.business,
                uuid.uuid4(),
            )

    def test_inactive_employee_loses_presence_on_heartbeat(self):
        connection_id = uuid.uuid4()

        register_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        self.staff_one_profile.is_active_employee = False
        self.staff_one_profile.save(
            update_fields=["is_active_employee"]
        )

        result = heartbeat_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        self.assertFalse(result)

        self.assertFalse(
            ChatPresenceConnection.objects.filter(
                connection_id=connection_id,
            ).exists()
        )

    def test_staff_cannot_register_presence_for_another_business(self):
        with self.assertRaises(PermissionDenied):
            register_presence_connection(
                self.staff_one,
                self.other_business,
                uuid.uuid4(),
            )

    def test_other_business_cannot_see_staff_presence(self):
        connection_id = uuid.uuid4()

        register_presence_connection(
            self.staff_one,
            self.business,
            connection_id,
        )

        other_business_online_ids = get_online_staff_ids(
            self.other_business
        )

        self.assertNotIn(
            self.staff_one.pk,
            other_business_online_ids,
        )

    def test_hr_admin_owner_and_customer_are_not_returned_as_online_staff(self):
        users = (
            self.hr,
            self.admin,
            self.owner,
            self.customer,
        )

        for user in users:
            self.create_connection(user)

        online_staff_ids = get_online_staff_ids(self.business)

        for user in users:
            with self.subTest(role=user.role):
                self.assertNotIn(
                    user.pk,
                    online_staff_ids,
                )



class StaffChatDirectoryTests(StaffChatTestDataMixin, TestCase):
    """Tests for staff and HR directories and their access restrictions."""

    def setUp(self):
        self.client.force_login(self.hr)

    def get_inbox_response(self):
        return self.client.get(
            reverse("staff_chat:inbox")
        )

    def get_directory_user_ids(self, response):
        return {
            user.pk
            for user in response.context["staff_directory"]
        }

    # ---------------------------------------------------------
    # HR DIRECTORY TESTS
    # ---------------------------------------------------------

    def test_hr_sees_eligible_staff_from_authorized_business(self):
        response = self.get_inbox_response()

        self.assertEqual(response.status_code, 200)

        directory_ids = self.get_directory_user_ids(response)

        self.assertIn(self.staff_one.pk, directory_ids)
        self.assertIn(self.staff_two.pk, directory_ids)

    def test_hr_cannot_see_staff_from_another_business(self):
        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(
            self.other_business_staff.pk,
            directory_ids,
        )

    def test_hr_does_not_appear_in_staff_directory(self):
        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(self.hr.pk, directory_ids)
        self.assertNotIn(self.other_hr.pk, directory_ids)

    def test_admin_owner_and_customer_do_not_appear_in_directory(self):
        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        for user in (self.admin, self.owner, self.customer):
            with self.subTest(role=user.role):
                self.assertNotIn(user.pk, directory_ids)

    def test_inactive_staff_account_is_excluded(self):
        self.staff_one.is_active = False
        self.staff_one.save(update_fields=["is_active"])

        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(self.staff_one.pk, directory_ids)
        self.assertIn(self.staff_two.pk, directory_ids)

    def test_inactive_employee_is_excluded(self):
        self.staff_one_profile.is_active_employee = False
        self.staff_one_profile.save(
            update_fields=["is_active_employee"]
        )

        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(self.staff_one.pk, directory_ids)
        self.assertIn(self.staff_two.pk, directory_ids)

    def test_staff_in_inactive_department_are_excluded(self):
        self.department.is_active = False
        self.department.save(update_fields=["is_active"])

        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(self.staff_one.pk, directory_ids)
        self.assertNotIn(self.staff_two.pk, directory_ids)

    def test_staff_in_inactive_business_are_excluded(self):
        self.business.is_active = False
        self.business.save(update_fields=["is_active"])

        response = self.get_inbox_response()

        self.assertEqual(response.status_code, 403)

    def test_other_business_hr_sees_only_their_business_staff(self):
        self.client.force_login(self.other_hr)

        response = self.get_inbox_response()

        self.assertEqual(response.status_code, 200)

        directory_ids = self.get_directory_user_ids(response)

        self.assertIn(
            self.other_business_staff.pk,
            directory_ids,
        )

        self.assertNotIn(self.staff_one.pk, directory_ids)
        self.assertNotIn(self.staff_two.pk, directory_ids)

    # ---------------------------------------------------------
    # STAFF DIRECTORY TESTS
    # ---------------------------------------------------------

    def test_regular_staff_can_see_eligible_colleagues(self):
        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        self.assertEqual(response.status_code, 200)

        directory_ids = self.get_directory_user_ids(response)

        self.assertIn(self.staff_two.pk, directory_ids)

    def test_regular_staff_do_not_see_themselves_in_directory(self):
        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(self.staff_one.pk, directory_ids)

    def test_regular_staff_cannot_see_other_business_employees(self):
        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(
            self.other_business_staff.pk,
            directory_ids,
        )

    def test_regular_staff_directory_excludes_inactive_accounts(self):
        self.staff_two.is_active = False
        self.staff_two.save(update_fields=["is_active"])

        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(self.staff_two.pk, directory_ids)

    def test_regular_staff_directory_excludes_inactive_employees(self):
        self.staff_two_profile.is_active_employee = False
        self.staff_two_profile.save(
            update_fields=["is_active_employee"]
        )

        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        directory_ids = self.get_directory_user_ids(response)

        self.assertNotIn(self.staff_two.pk, directory_ids)


    def test_regular_staff_directory_excludes_inactive_departments(self):
        inactive_department = Department.objects.create(
            business=self.business,
            name="Inactive Department",
            code="CHAT-INACTIVE",
            is_active=True,
        )

        inactive_staff = User.objects.create_user(
            username="chat_inactive_department_staff",
            email="chatinactive@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        StaffProfile.objects.create(
            user=inactive_staff,
            employee_id="CHAT-EMP-004",
            department=inactive_department,
            designation="Assistant",
        )

        inactive_department.is_active = False
        inactive_department.save(update_fields=["is_active"])

        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        self.assertEqual(response.status_code, 200)

        directory_ids = self.get_directory_user_ids(response)

        self.assertIn(self.staff_two.pk, directory_ids)
        self.assertNotIn(inactive_staff.pk, directory_ids)


    def test_regular_staff_directory_excludes_inactive_businesses(self):
        self.business.is_active = False
        self.business.save(update_fields=["is_active"])

        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        self.assertEqual(response.status_code, 403)

    def test_regular_staff_receive_is_hr_false(self):
        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["is_hr"])

    # ---------------------------------------------------------
    # EMPLOYEE INFORMATION TESTS
    # ---------------------------------------------------------

    def test_directory_includes_employee_profile_information(self):
        self.client.force_login(self.staff_one)

        response = self.get_inbox_response()

        colleague = response.context["staff_directory"].get(
            pk=self.staff_two.pk
        )

        self.assertEqual(
            colleague.staff_profile.employee_id,
            "CHAT-EMP-002",
        )

        self.assertEqual(
            colleague.staff_profile.designation,
            "Assistant",
        )

        self.assertEqual(
            colleague.staff_profile.department,
            self.department,
        )

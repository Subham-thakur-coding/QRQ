
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Business, BusinessMembership
from customers.models import CustomerProfile
from departments.models import Department
from counters.models import Counter
from staff.models import StaffProfile

from .models import Escalation, EscalationAudit


class EscalationSecurityTests(TestCase):

    def setUp(self):
        self.business = Business.objects.create(
            name="Test Clinic",
        )
        self.other_business = Business.objects.create(
            name="Other Clinic",
        )

        self.department = Department.objects.create(
            business=self.business,
            name="General Department",
            code="GEN",
        )
        self.other_department = Department.objects.create(
            business=self.other_business,
            name="Other Department",
            code="OTH",
        )

        self.counter = Counter.objects.create(
            department=self.department,
            name="Counter 1",
            code="C1",
        )
        self.other_counter = Counter.objects.create(
            department=self.other_department,
            name="Counter 2",
            code="C2",
        )

        self.customer_user = self.create_user(
            "customer",
            User.Role.CUSTOMER,
        )
        self.other_customer_user = self.create_user(
            "othercustomer",
            User.Role.CUSTOMER,
        )

        self.customer = CustomerProfile.objects.create(
            user=self.customer_user,
        )
        self.other_customer = CustomerProfile.objects.create(
            user=self.other_customer_user,
        )

        self.staff_user = self.create_user(
            "staff",
            User.Role.STAFF,
        )
        self.other_staff_user = self.create_user(
            "otherstaff",
            User.Role.STAFF,
        )
        self.inactive_staff_user = self.create_user(
            "inactivestaff",
            User.Role.STAFF,
        )

        self.staff_profile = StaffProfile.objects.create(
            user=self.staff_user,
            employee_id="EMP001",
            is_active_employee=True,
        )
        self.other_staff_profile = StaffProfile.objects.create(
            user=self.other_staff_user,
            employee_id="EMP002",
            is_active_employee=True,
        )
        self.inactive_staff_profile = StaffProfile.objects.create(
            user=self.inactive_staff_user,
            employee_id="EMP003",
            is_active_employee=False,
        )

        self.counter.assigned_staff.add(self.staff_user)
        self.counter.assigned_staff.add(self.inactive_staff_user)
        self.other_counter.assigned_staff.add(self.other_staff_user)

        self.admin_user = self.create_user(
            "admin",
            User.Role.ADMIN,
        )
        self.other_admin_user = self.create_user(
            "otheradmin",
            User.Role.ADMIN,
        )

        BusinessMembership.objects.create(
            business=self.business,
            user=self.admin_user,
            role=BusinessMembership.Role.ADMIN,
            is_active=True,
        )

        BusinessMembership.objects.create(
            business=self.other_business,
            user=self.other_admin_user,
            role=BusinessMembership.Role.ADMIN,
            is_active=True,
        )

        self.customer_escalation = self.create_escalation(
            customer=self.customer,
            business=self.business,
            subject="Customer complaint",
        )

        self.other_customer_escalation = self.create_escalation(
            customer=self.other_customer,
            business=self.business,
            subject="Another customer complaint",
        )

        self.other_business_escalation = self.create_escalation(
            customer=self.customer,
            business=self.other_business,
            subject="Other clinic complaint",
        )

    def create_user(self, username, role):
        return get_user_model().objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password="QrQ!Secure2026Pass",
            role=role,
        )

    def create_escalation(self, customer, business, subject):
        return Escalation.objects.create(
            business=business,
            customer=customer,
            category=Escalation.Category.OTHER,
            subject=subject,
            description="This is a test escalation description.",
        )

    # -------------------------------------------------
    # CUSTOMER ACCESS
    # -------------------------------------------------

    def test_customer_list_contains_only_own_escalations(self):
        self.client.force_login(self.customer_user)

        response = self.client.get(
            reverse("escalations:customer_list")
        )

        self.assertEqual(response.status_code, 200)

        escalations = list(response.context["escalations"])

        self.assertIn(self.customer_escalation, escalations)
        self.assertNotIn(self.other_customer_escalation, escalations)

    def test_customer_can_view_own_escalation(self):
        self.client.force_login(self.customer_user)

        response = self.client.get(
            reverse(
                "escalations:customer_detail",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_customer_cannot_view_another_customers_escalation(self):
        self.client.force_login(self.customer_user)

        response = self.client.get(
            reverse(
                "escalations:customer_detail",
                kwargs={
                    "tracking_id": self.other_customer_escalation.tracking_id
                },
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_customer_can_create_escalation(self):
        self.client.force_login(self.customer_user)

        response = self.client.post(
            reverse("escalations:create"),
            {
                "business": self.business.pk,
                "visit": "",
                "category": Escalation.Category.BILLING,
                "subject": "Incorrect billing amount",
                "description": "The amount charged is incorrect.",
            },
        )

        self.assertEqual(response.status_code, 302)

        escalation = Escalation.objects.get(
            subject="Incorrect billing amount"
        )

        self.assertEqual(escalation.customer, self.customer)
        self.assertEqual(escalation.business, self.business)
        self.assertEqual(escalation.priority, Escalation.Priority.MEDIUM)
        self.assertEqual(escalation.status, Escalation.Status.OPEN)

    def test_anonymous_user_cannot_view_customer_escalations(self):
        response = self.client.get(
            reverse("escalations:customer_list")
        )

        self.assertEqual(response.status_code, 302)

    def test_staff_cannot_access_customer_escalation_list(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("escalations:customer_list")
        )

        self.assertEqual(response.status_code, 403)

    # -------------------------------------------------
    # STAFF ACCESS AND BUSINESS ISOLATION
    # -------------------------------------------------

    def test_staff_list_contains_only_accessible_business_escalations(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("escalations:staff_list")
        )

        self.assertEqual(response.status_code, 200)

        escalations = list(response.context["escalations"])

        self.assertIn(self.customer_escalation, escalations)
        self.assertNotIn(self.other_business_escalation, escalations)

    def test_staff_cannot_view_escalation_outside_accessible_business(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse(
                "escalations:staff_detail",
                kwargs={
                    "tracking_id": self.other_business_escalation.tracking_id
                },
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_employee_cannot_access_staff_escalations(self):
        self.client.force_login(self.inactive_staff_user)

        response = self.client.get(
            reverse("escalations:staff_list")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["escalations"].count(), 0)

    def test_staff_can_claim_unassigned_escalation(self):
        self.client.force_login(self.staff_user)

        response = self.client.post(
            reverse(
                "escalations:claim",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            )
        )

        self.assertEqual(response.status_code, 302)

        self.customer_escalation.refresh_from_db()

        self.assertEqual(
            self.customer_escalation.assigned_to,
            self.staff_user,
        )

        audit = EscalationAudit.objects.get(
            escalation=self.customer_escalation,
            action=EscalationAudit.Action.STAFF_ASSIGNED,
        )

        self.assertEqual(audit.actor, self.staff_user)
        self.assertEqual(audit.new_assigned_to, self.staff_user)

    def test_staff_cannot_claim_escalation_assigned_to_another_staff(self):
        self.customer_escalation.assigned_to = self.other_staff_user
        self.customer_escalation.save()

        self.client.force_login(self.staff_user)

        self.client.post(
            reverse(
                "escalations:claim",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            )
        )

        self.customer_escalation.refresh_from_db()

        self.assertEqual(
            self.customer_escalation.assigned_to,
            self.other_staff_user,
        )

    def test_assigned_staff_can_move_escalation_to_review(self):
        self.customer_escalation.assigned_to = self.staff_user
        self.customer_escalation.save()

        self.client.force_login(self.staff_user)

        response = self.client.post(
            reverse(
                "escalations:update",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            ),
            {"action": "review"},
        )

        self.assertEqual(response.status_code, 302)

        self.customer_escalation.refresh_from_db()

        self.assertEqual(
            self.customer_escalation.status,
            Escalation.Status.IN_REVIEW,
        )

        audit = EscalationAudit.objects.get(
            escalation=self.customer_escalation,
            action=EscalationAudit.Action.STATUS_CHANGED,
        )

        self.assertEqual(audit.previous_status, Escalation.Status.OPEN)
        self.assertEqual(audit.new_status, Escalation.Status.IN_REVIEW)

    def test_unassigned_staff_cannot_update_escalation(self):
        self.client.force_login(self.staff_user)

        self.client.post(
            reverse(
                "escalations:update",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            ),
            {"action": "review"},
        )

        self.customer_escalation.refresh_from_db()

        self.assertEqual(
            self.customer_escalation.status,
            Escalation.Status.OPEN,
        )

    def test_internal_note_is_saved_and_audited(self):
        self.customer_escalation.assigned_to = self.staff_user
        self.customer_escalation.save()

        self.client.force_login(self.staff_user)

        response = self.client.post(
            reverse(
                "escalations:update",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            ),
            {
                "action": "review",
                "internal_notes": "Called customer for clarification.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.customer_escalation.refresh_from_db()

        self.assertIn(
            "Called customer for clarification.",
            self.customer_escalation.internal_notes,
        )

        audit = EscalationAudit.objects.get(
            escalation=self.customer_escalation,
            action=EscalationAudit.Action.INTERNAL_NOTE_ADDED,
        )

        self.assertEqual(
            audit.note,
            "Called customer for clarification.",
        )
        self.assertEqual(audit.actor, self.staff_user)

    # -------------------------------------------------
    # ADMIN / OWNER BUSINESS ISOLATION
    # -------------------------------------------------

    def test_admin_list_contains_only_managed_business_escalations(self):
        self.client.force_login(self.admin_user)

        response = self.client.get(
            reverse("escalations:management_list")
        )

        self.assertEqual(response.status_code, 200)

        escalations = list(response.context["escalations"])

        self.assertIn(self.customer_escalation, escalations)
        self.assertNotIn(self.other_business_escalation, escalations)

    def test_admin_cannot_view_escalation_outside_membership(self):
        self.client.force_login(self.admin_user)

        response = self.client.get(
            reverse(
                "escalations:management_detail",
                kwargs={
                    "tracking_id": self.other_business_escalation.tracking_id
                },
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_admin_cannot_manage_escalation_outside_membership(self):
        self.client.force_login(self.admin_user)

        response = self.client.post(
            reverse(
                "escalations:management_update",
                kwargs={
                    "tracking_id": self.other_business_escalation.tracking_id
                },
            ),
            {
                "action": "change_priority",
                "priority": Escalation.Priority.URGENT,
            },
        )

        self.assertEqual(response.status_code, 404)

        self.other_business_escalation.refresh_from_db()

        self.assertEqual(
            self.other_business_escalation.priority,
            Escalation.Priority.MEDIUM,
        )

    def test_admin_can_change_priority_and_audit_it(self):
        self.client.force_login(self.admin_user)

        response = self.client.post(
            reverse(
                "escalations:management_update",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            ),
            {
                "action": "change_priority",
                "priority": Escalation.Priority.URGENT,
            },
        )

        self.assertEqual(response.status_code, 302)

        self.customer_escalation.refresh_from_db()

        self.assertEqual(
            self.customer_escalation.priority,
            Escalation.Priority.URGENT,
        )

        audit = EscalationAudit.objects.get(
            escalation=self.customer_escalation,
            action=EscalationAudit.Action.PRIORITY_CHANGED,
        )

        self.assertEqual(audit.actor, self.admin_user)
        self.assertEqual(audit.previous_priority, Escalation.Priority.MEDIUM)
        self.assertEqual(audit.new_priority, Escalation.Priority.URGENT)

    def test_admin_can_assign_eligible_staff_and_audit_it(self):
        self.client.force_login(self.admin_user)

        response = self.client.post(
            reverse(
                "escalations:management_update",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            ),
            {
                "action": "assign_staff",
                "staff_id": self.staff_user.pk,
            },
        )

        self.assertEqual(response.status_code, 302)

        self.customer_escalation.refresh_from_db()

        self.assertEqual(
            self.customer_escalation.assigned_to,
            self.staff_user,
        )

        audit = EscalationAudit.objects.get(
            escalation=self.customer_escalation,
            action=EscalationAudit.Action.STAFF_ASSIGNED,
        )

        self.assertEqual(audit.actor, self.admin_user)
        self.assertEqual(audit.new_assigned_to, self.staff_user)

    def test_admin_cannot_assign_staff_from_another_business(self):
        self.client.force_login(self.admin_user)

        self.client.post(
            reverse(
                "escalations:management_update",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            ),
            {
                "action": "assign_staff",
                "staff_id": self.other_staff_user.pk,
            },
        )

        self.customer_escalation.refresh_from_db()

        self.assertIsNone(self.customer_escalation.assigned_to)

    def test_admin_can_unassign_staff_and_audit_it(self):
        self.customer_escalation.assigned_to = self.staff_user
        self.customer_escalation.save()

        self.client.force_login(self.admin_user)

        response = self.client.post(
            reverse(
                "escalations:management_update",
                kwargs={
                    "tracking_id": self.customer_escalation.tracking_id
                },
            ),
            {"action": "unassign_staff"},
        )

        self.assertEqual(response.status_code, 302)

        self.customer_escalation.refresh_from_db()

        self.assertIsNone(self.customer_escalation.assigned_to)

        audit = EscalationAudit.objects.get(
            escalation=self.customer_escalation,
            action=EscalationAudit.Action.STAFF_UNASSIGNED,
        )

        self.assertEqual(audit.actor, self.admin_user)
        self.assertEqual(audit.previous_assigned_to, self.staff_user)
        self.assertIsNone(audit.new_assigned_to)

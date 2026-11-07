
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth import get_user_model

from core.models import Business
from customers.models import CustomerProfile
from departments.models import Department, Service
from counters.models import Counter
from staff.models import StaffProfile
from visits.models import Visit
from queues.models import QueueTicket
from queues.realtime import get_queue_group_name
from queues.snapshots import (
    get_customer_queue_snapshot,
    get_staff_queue_snapshot,
    get_tv_queue_snapshot,
    get_hospital_queue_snapshot,
)

User = get_user_model()


class StaffQueueSecurityTests(TestCase):

    def setUp(self):
        self.business = Business.objects.create(
            name="Test Clinic",
            business_type=Business.BusinessType.CLINIC,
            is_active=True,
        )

        self.department = Department.objects.create(
            business=self.business,
            name="General Medicine",
            code="GEN",
            is_active=True,
        )

        self.service = Service.objects.create(
            department=self.department,
            name="General Consultation",
            estimated_duration=15,
            fee=300,
            is_active=True,
        )

        self.staff_user = User.objects.create_user(
            username="staff_one",
            email="staff1@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
            is_active=True,
        )

        self.other_staff = User.objects.create_user(
            username="staff_two",
            email="staff2@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
            is_active=True,
        )

        self.staff_profile = StaffProfile.objects.create(
            user=self.staff_user,
            employee_id="EMP-TEST-001",
            department=self.department,
            is_active_employee=True,
        )

        StaffProfile.objects.create(
            user=self.other_staff,
            employee_id="EMP-TEST-002",
            department=self.department,
            is_active_employee=True,
        )

        self.counter_one = Counter.objects.create(
            department=self.department,
            name="Counter One",
            code="C1",
            is_active=True,
        )

        self.counter_two = Counter.objects.create(
            department=self.department,
            name="Counter Two",
            code="C2",
            is_active=True,
        )

        self.counter_one.assigned_staff.add(self.staff_user)
        self.counter_two.assigned_staff.add(self.other_staff)

        self.customer_user = User.objects.create_user(
            username="customer_one",
            email="customer1@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
            is_active=True,
        )

        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer_user,
        )

        self.visit = Visit.objects.create(
            business=self.business,
            customer=self.customer_profile,
            department=self.department,
            service=self.service,
            status=Visit.Status.WAITING,
        )

        self.ticket = QueueTicket.objects.create(
            visit=self.visit,
            business=self.business,
            department=self.department,
            counter=self.counter_one,
            queue_date=timezone.localdate(),
            token_number=1,
            status=QueueTicket.Status.CALLED,
        )

        self.url = reverse("queues:staff_queue")

    # --------------------------------------------------
    # Staff queue security tests
    # --------------------------------------------------

    def test_active_assigned_staff_can_access_queue(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["counter_rows"]), 1)

        self.assertEqual(
            response.context["counter_rows"][0]["counter"],
            self.counter_one,
        )

    def test_inactive_employee_gets_no_assigned_counters(self):
        self.staff_profile.is_active_employee = False
        self.staff_profile.save(update_fields=["is_active_employee"])

        self.client.force_login(self.staff_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["counter_rows"]), 0)

    def test_staff_cannot_access_another_staff_counter(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        visible_counters = [
            row["counter"]
            for row in response.context["counter_rows"]
        ]

        self.assertIn(self.counter_one, visible_counters)
        self.assertNotIn(self.counter_two, visible_counters)

    def test_customer_cannot_access_staff_queue(self):
        self.client.force_login(self.customer_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_is_redirected_from_staff_queue(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)
    # --------------------------------------------------
    # Staff snapshot endpoint tests
    # --------------------------------------------------

    def test_active_staff_can_retrieve_queue_snapshot(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("queues:staff_queue_snapshot")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

        data = response.json()

        self.assertEqual(data["counter_count"], 1)
        self.assertEqual(len(data["counter_rows"]), 1)
        self.assertEqual(
            data["counter_rows"][0]["counter_id"],
            self.counter_one.pk,
        )

    def test_staff_snapshot_excludes_other_staff_counters(self): # type: ignore
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("queues:staff_queue_snapshot")
        )

        data = response.json()

        visible_counter_ids = [
            row["counter_id"]
            for row in data["counter_rows"]
        ]

        self.assertIn(self.counter_one.pk, visible_counter_ids)
        self.assertNotIn(self.counter_two.pk, visible_counter_ids)

    def test_inactive_employee_gets_empty_snapshot(self):
        self.staff_profile.is_active_employee = False
        self.staff_profile.save(update_fields=["is_active_employee"])

        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("queues:staff_queue_snapshot")
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["counter_count"], 0)
        self.assertEqual(data["counter_rows"], [])

    def test_customer_cannot_access_staff_snapshot(self):
        self.client.force_login(self.customer_user)

        response = self.client.get(
            reverse("queues:staff_queue_snapshot")
        )

        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_is_redirected_from_staff_snapshot(self):
        response = self.client.get(
            reverse("queues:staff_queue_snapshot")
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    # --------------------------------------------------
    # Customer snapshot tests
    # --------------------------------------------------

    def test_customer_snapshot_returns_expected_data(self):
        data = get_customer_queue_snapshot(
            self.visit.visit_id,
            self.customer_user.pk,
        )

        self.assertIsNotNone(data)

        expected_fields = {
            "token",
            "status",
            "status_display",
            "department",
            "service",
            "position",
            "waiting_count",
            "current_serving",
            "counter",
            "estimated_wait",
            "is_completed",
        }

        self.assertEqual(set(data.keys()), expected_fields)
        self.assertEqual(data["status"], QueueTicket.Status.CALLED)
        self.assertEqual(data["department"], self.department.name)
        self.assertEqual(data["service"], self.service.name)
        self.assertEqual(data["counter"], self.counter_one.name)
        self.assertFalse(data["is_completed"])

    def test_customer_cannot_retrieve_another_users_snapshot(self):
        data = get_customer_queue_snapshot(
            self.visit.visit_id,
            self.other_staff.pk,
        )

        self.assertIsNone(data)

    def test_customer_snapshot_calculates_waiting_position(self):
        self.ticket.status = QueueTicket.Status.WAITING
        self.ticket.save(update_fields=["status"])

        data = get_customer_queue_snapshot(
            self.visit.visit_id,
            self.customer_user.pk,
        )

        self.assertEqual(data["position"], 1)
        self.assertEqual(data["waiting_count"], 1)
        self.assertEqual(data["estimated_wait"], 0)

    # --------------------------------------------------
    # Staff snapshot tests
    # --------------------------------------------------

    def test_staff_snapshot_returns_assigned_counter_data(self):
        data = get_staff_queue_snapshot(self.staff_user)

        self.assertEqual(data["counter_count"], 1)
        self.assertEqual(data["stats"]["called"], 1)

        row = data["counter_rows"][0]

        self.assertEqual(row["counter_id"], self.counter_one.pk)
        self.assertEqual(row["counter_name"], self.counter_one.name)
        self.assertEqual(row["department_name"], self.department.name)
        self.assertEqual(row["waiting_count"], 0)
        self.assertEqual(row["active_count"], 1)

        ticket = row["active_tickets"][0]

        self.assertEqual(ticket["id"], self.ticket.pk)
        self.assertEqual(ticket["token"], self.ticket.display_token)
        self.assertEqual(ticket["status"], QueueTicket.Status.CALLED)
        self.assertEqual(ticket["service"], self.service.name)
        self.assertTrue(ticket["document_url"])

    def test_staff_snapshot_excludes_other_staff_counters(self):
        data = get_staff_queue_snapshot(self.staff_user)

        counter_ids = [
            row["counter_id"]
            for row in data["counter_rows"]
        ]

        self.assertEqual(counter_ids, [self.counter_one.pk])
        self.assertNotIn(self.counter_two.pk, counter_ids)

    def test_inactive_employee_gets_empty_staff_snapshot(self):
        self.staff_profile.is_active_employee = False
        self.staff_profile.save(update_fields=["is_active_employee"])

        data = get_staff_queue_snapshot(self.staff_user)

        self.assertEqual(data["counter_count"], 0)
        self.assertEqual(data["counter_rows"], [])
        self.assertEqual(data["stats"]["waiting"], 0)
        self.assertEqual(data["stats"]["called"], 0)

    def test_staff_snapshot_calculates_department_waiting_count(self):
        QueueTicket.objects.create(
            visit=Visit.objects.create(
                business=self.business,
                customer=self.customer_profile,
                department=self.department,
                service=self.service,
                status=Visit.Status.WAITING,
            ),
            business=self.business,
            department=self.department,
            counter=None,
            queue_date=timezone.localdate(),
            token_number=2,
            status=QueueTicket.Status.WAITING,
        )

        data = get_staff_queue_snapshot(self.staff_user)

        row = data["counter_rows"][0]

        self.assertEqual(row["waiting_count"], 1)
        self.assertEqual(data["stats"]["waiting"], 1)

    # --------------------------------------------------
    # Individual TV snapshot tests
    # --------------------------------------------------

    def test_individual_tv_snapshot_returns_expected_data(self):
        # The recently_called query requires called_at to be populated.
        self.ticket.called_at = timezone.now()
        self.ticket.save(update_fields=["called_at"])

        data = get_tv_queue_snapshot(
            self.business.pk,
            self.department.pk,
        )

        self.assertEqual(data["event"], "queue_updated")
        self.assertEqual(data["waiting_count"], 0)
        self.assertEqual(len(data["counters"]), 2)

        counter_data = {
            item["name"]: item
            for item in data["counters"]
        }

        self.assertEqual(
            counter_data[self.counter_one.name]["token"],
            self.ticket.display_token,
        )

        self.assertEqual(
            counter_data[self.counter_one.name]["status"],
            self.ticket.get_status_display(),
        )

        self.assertIsNone(
            counter_data[self.counter_two.name]["token"]
        )

        self.assertIsNone(
            counter_data[self.counter_two.name]["status"]
        )

        self.assertEqual(len(data["recently_called"]), 1)

        self.assertEqual(
            data["recently_called"][0]["token"],
            self.ticket.display_token,
        )

        self.assertIn("updated_at", data)

    # --------------------------------------------------
    # Hospital TV snapshot tests
    # --------------------------------------------------

    def test_hospital_tv_snapshot_returns_expected_data(self):
        data = get_hospital_queue_snapshot(
            self.business.pk,
            [self.department.pk],
        )

        self.assertEqual(data["event"], "hospital_queue_updated")
        self.assertEqual(len(data["departments"]), 1)

        department = data["departments"][0]

        self.assertEqual(department["id"], self.department.pk)
        self.assertEqual(department["name"], self.department.name)
        self.assertEqual(department["code"], self.department.code)
        self.assertEqual(department["waiting_count"], 0)
        self.assertEqual(department["active_counters"], 2)
        self.assertEqual(len(department["counters"]), 2)

        counter_data = {
            item["id"]: item
            for item in department["counters"]
        }

        self.assertEqual(
            counter_data[self.counter_one.pk]["token"],
            self.ticket.display_token,
        )

        self.assertEqual(
            counter_data[self.counter_one.pk]["status"],
            self.ticket.get_status_display(),
        )

        self.assertIsNone(
            counter_data[self.counter_two.pk]["token"]
        )

        self.assertIsNone(
            counter_data[self.counter_two.pk]["status"]
        )

        self.assertIn("updated_at", data)

    # --------------------------------------------------
    # Individual TV polling endpoint tests
    # --------------------------------------------------

    def test_individual_tv_endpoint_returns_queue_snapshot(self):
        self.ticket.called_at = timezone.now()
        self.ticket.save(update_fields=["called_at"])

        response = self.client.get(
            reverse(
                "queues:tv_snapshot",
                kwargs={
                    "business_slug": self.business.slug,
                    "department_id": self.department.pk,
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

        data = response.json()

        self.assertEqual(data["event"], "queue_updated")
        self.assertEqual(data["waiting_count"], 0)
        self.assertEqual(len(data["counters"]), 2)

    def test_individual_tv_endpoint_rejects_invalid_department(self):
        response = self.client.get(
            reverse(
                "queues:tv_snapshot",
                kwargs={
                    "business_slug": self.business.slug,
                    "department_id": 999999,
                },
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_individual_tv_endpoint_rejects_inactive_department(self):
        self.department.is_active = False
        self.department.save(update_fields=["is_active"])

        response = self.client.get(
            reverse(
                "queues:tv_snapshot",
                kwargs={
                    "business_slug": self.business.slug,
                    "department_id": self.department.pk,
                },
            )
        )

        self.assertEqual(response.status_code, 404)

    # --------------------------------------------------
    # Hospital TV polling endpoint tests
    # --------------------------------------------------

    def test_hospital_tv_endpoint_returns_queue_snapshot(self):
        response = self.client.get(
            reverse(
                "queues:tv_hospital_snapshot",
                kwargs={
                    "business_slug": self.business.slug,
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

        data = response.json()

        self.assertEqual(data["event"], "hospital_queue_updated")
        self.assertEqual(len(data["departments"]), 1)

        department = data["departments"][0]

        self.assertEqual(department["id"], self.department.pk)
        self.assertEqual(len(department["counters"]), 2)

    def test_hospital_tv_endpoint_rejects_inactive_business(self):
        self.business.is_active = False
        self.business.save(update_fields=["is_active"])

        response = self.client.get(
            reverse(
                "queues:tv_hospital_snapshot",
                kwargs={
                    "business_slug": self.business.slug,
                },
            )
        )
        self.assertEqual(response.status_code, 404)
    # --------------------------------------------------
    # Empty TV queue tests
    # --------------------------------------------------
    def test_tv_snapshots_return_empty_queue_without_tickets(self):
        self.ticket.delete()

        individual_data = get_tv_queue_snapshot(
            self.business.pk,
            self.department.pk,
        )

        hospital_data = get_hospital_queue_snapshot(
            self.business.pk,
            [self.department.pk],
        )

        self.assertEqual(individual_data["waiting_count"], 0)
        self.assertEqual(len(individual_data["counters"]), 2)
        self.assertEqual(individual_data["recently_called"], [])

        for counter in individual_data["counters"]:
            self.assertIsNone(counter["token"])
            self.assertIsNone(counter["status"])

        department = hospital_data["departments"][0]

        self.assertEqual(department["waiting_count"], 0)
        self.assertEqual(department["active_counters"], 2)
        self.assertEqual(len(department["counters"]), 2)

        for counter in department["counters"]:
            self.assertIsNone(counter["token"])
            self.assertIsNone(counter["status"])


class QueueRealtimeUtilityTests(TestCase):

    def test_group_name_accepts_date_object(self):
        queue_date = timezone.datetime(2026, 11, 7).date()

        self.assertEqual(
            get_queue_group_name(12, 5, queue_date),
            "queue_12_5_20261107",
        )

    def test_group_name_accepts_iso_date_string(self):
        self.assertEqual(
            get_queue_group_name(12, 5, "2026-11-07"),
            "queue_12_5_20261107",
        )

    def test_group_name_accepts_compact_date_string(self):
        self.assertEqual(
            get_queue_group_name(12, 5, "20261107"),
            "queue_12_5_20261107",
        )


from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.utils import timezone

from core.models import Business
from customers.models import CustomerProfile
from departments.models import Department, Service
from visits.models import Visit
from queues.models import QueueTicket


User = get_user_model()


class CustomerVisitSecurityTests(TestCase):

    def setUp(self):
        # Create business.
        self.business = Business.objects.create(
            name="Visit Test Clinic",
            business_type=Business.BusinessType.CLINIC,
            is_active=True,
        )

        # Create department.
        self.department = Department.objects.create(
            business=self.business,
            name="General Medicine",
            code="GEN",
            is_active=True,
        )

        # Create service.
        self.service = Service.objects.create(
            department=self.department,
            name="Consultation",
            estimated_duration=15,
            fee=300,
            is_active=True,
        )

        # Create first customer.
        self.customer_one = User.objects.create_user(
            username="customer_one",
            email="customer1@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
            is_active=True,
        )

        self.profile_one = CustomerProfile.objects.create(
            user=self.customer_one,
        )

        # Create second customer.
        self.customer_two = User.objects.create_user(
            username="customer_two",
            email="customer2@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
            is_active=True,
        )

        self.profile_two = CustomerProfile.objects.create(
            user=self.customer_two,
        )

        # Create visit belonging to customer one.
        self.visit_one = Visit.objects.create(
            business=self.business,
            customer=self.profile_one,
            department=self.department,
            service=self.service,
            status=Visit.Status.REGISTERED,
        )

        # Create visit belonging to customer two.
        self.visit_two = Visit.objects.create(
            business=self.business,
            customer=self.profile_two,
            department=self.department,
            service=self.service,
            status=Visit.Status.REGISTERED,
        )

        # Create queue ticket for customer one's visit.
        self.ticket_one = QueueTicket.objects.create(
            visit=self.visit_one,
            business=self.business,
            department=self.department,
            queue_date=timezone.localdate(),
            token_number=1,
            status=QueueTicket.Status.WAITING,
        )

    def test_customer_history_contains_only_own_visits(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse("visits:history")
        )

        self.assertEqual(response.status_code, 200)

        visible_visit_ids = [
            row["visit"].pk
            for row in response.context["visit_rows"]
        ]

        self.assertIn(self.visit_one.pk, visible_visit_ids)
        self.assertNotIn(self.visit_two.pk, visible_visit_ids)

    def test_customer_cannot_view_another_customers_visit(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "visits:detail",
                kwargs={"visit_id": self.visit_two.visit_id},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_customer_can_view_own_visit(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "visits:detail",
                kwargs={"visit_id": self.visit_one.visit_id},
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_anonymous_user_cannot_access_visit_history(self):
        response = self.client.get(
            reverse("visits:history")
        )

        self.assertEqual(response.status_code, 302)

    def test_staff_cannot_access_customer_visit_history(self):
        staff_user = User.objects.create_user(
            username="test_staff",
            email="staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
            is_active=True,
        )

        self.client.force_login(staff_user)

        response = self.client.get(
            reverse("visits:history")
        )

        self.assertEqual(response.status_code, 403)

    def test_customer_can_retrieve_own_token_snapshot(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "visits:token_snapshot",
                kwargs={"visit_id": self.visit_one.visit_id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/json",
        )

        data = response.json()

        self.assertIn("token", data)
        self.assertIn("status", data)
        self.assertIn("position", data)

    def test_customer_cannot_retrieve_another_customers_snapshot(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "visits:token_snapshot",
                kwargs={"visit_id": self.visit_two.visit_id},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_anonymous_user_cannot_retrieve_token_snapshot(self):
        response = self.client.get(
            reverse(
                "visits:token_snapshot",
                kwargs={"visit_id": self.visit_one.visit_id},
            )
        )

        self.assertEqual(response.status_code, 302)

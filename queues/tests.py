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


User = get_user_model()


class StaffQueueSecurityTests(TestCase):

    def setUp(self):
        # Create business.
        self.business = Business.objects.create(
            name="Test Clinic",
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
            name="General Consultation",
            estimated_duration=15,
            fee=300,
            is_active=True,
        )

        # Create two staff users.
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

        # Create staff profiles.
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

        # Create two counters.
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

        # Assign each staff member to a different counter.
        self.counter_one.assigned_staff.add(self.staff_user)
        self.counter_two.assigned_staff.add(self.other_staff)

        # Create customer.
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

        # Create visit.
        self.visit = Visit.objects.create(
            business=self.business,
            customer=self.customer_profile,
            department=self.department,
            service=self.service,
            status=Visit.Status.WAITING,
        )

        # Create queue ticket.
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
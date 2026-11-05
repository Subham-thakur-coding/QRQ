
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import Invoice
from core.models import Business, BusinessMembership
from counters.models import Counter
from customers.models import CustomerProfile
from departments.models import Department, Service
from escalations.models import Escalation
from queues.models import QueueTicket
from visits.models import Visit


class AnalyticsDashboardTests(TestCase):

    def setUp(self):
        self.today = timezone.localdate()
        self.url = reverse("analytics:dashboard")

        self.business = Business.objects.create(
            name="Analytics Test Clinic",
        )
        self.other_business = Business.objects.create(
            name="Other Analytics Clinic",
        )

        self.admin = self.create_user(
            "analytics_admin",
            User.Role.ADMIN,
        )
        self.owner = self.create_user(
            "analytics_owner",
            User.Role.OWNER,
        )
        self.hr = self.create_user(
            "analytics_hr",
            User.Role.HR,
        )
        self.staff = self.create_user(
            "analytics_staff",
            User.Role.STAFF,
        )
        self.customer = self.create_user(
            "analytics_customer",
            User.Role.CUSTOMER,
        )

        self.add_membership(
            self.admin,
            self.business,
            BusinessMembership.Role.ADMIN,
        )
        self.add_membership(
            self.owner,
            self.business,
            BusinessMembership.Role.OWNER,
        )
        self.add_membership(
            self.hr,
            self.business,
            BusinessMembership.Role.HR,
        )

        self.department = Department.objects.create(
            business=self.business,
            name="General Medicine",
            code="GEN",
        )
        self.service = Service.objects.create(
            department=self.department,
            name="Consultation",
            estimated_duration=15,
            fee=Decimal("300.00"),
        )
        self.counter = Counter.objects.create(
            department=self.department,
            name="Counter One",
            code="C1",
        )

        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer,
        )

    def create_user(self, username, role):
        return get_user_model().objects.create_user(
            username=username,
            email=f"{username}@test.com",
            password="TestPassword123!",
            role=role,
        )

    def add_membership(self, user, business, role, is_active=True):
        return BusinessMembership.objects.create(
            user=user,
            business=business,
            role=role,
            is_active=is_active,
        )

    def create_visit(self, business=None, status=Visit.Status.COMPLETED):
        business = business or self.business

        if business == self.business:
            department = self.department
            service = self.service
        else:
            department, _ = Department.objects.get_or_create(
                business=business,
                code="OTHER",
                defaults={"name": "Other Department"},
            )
            service, _ = Service.objects.get_or_create(
                department=department,
                name="Other Service",
                defaults={"estimated_duration": 15},
            )

        return Visit.objects.create(
            business=business,
            customer=self.customer_profile,
            department=department,
            service=service,
            status=status,
        )

    def create_ticket(
        self,
        visit,
        token_number,
        status=QueueTicket.Status.COMPLETED,
        counter=None,
    ):
        return QueueTicket.objects.create(
            visit=visit,
            business=visit.business,
            department=visit.department,
            counter=counter,
            queue_date=self.today,
            token_number=token_number,
            status=status,
        )

    def create_invoice(self, visit, status, amount):
        return Invoice.objects.create(
            visit=visit,
            business=visit.business,
            amount=Decimal(amount),
            currency="INR",
            payment_status=status,
            created_by=self.admin,
        )

    def create_escalation(self, business, status):
        return Escalation.objects.create(
            business=business,
            customer=self.customer_profile,
            category=Escalation.Category.OTHER,
            subject="Analytics test escalation",
            description="This is a test escalation description.",
            status=status,
        )

    # --------------------------------------------------
    # ACCESS CONTROL
    # --------------------------------------------------

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_customer_cannot_access_analytics(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_staff_cannot_access_analytics(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_access_analytics(self):
        self.client.force_login(self.hr)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_admin_can_access_analytics(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["business"], self.business)

    def test_owner_can_access_analytics(self):
        self.client.force_login(self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["business"], self.business)

    # --------------------------------------------------
    # BUSINESS MEMBERSHIP
    # --------------------------------------------------

    def test_user_without_membership_sees_no_business_access(self):
        unassigned_admin = self.create_user(
            "unassigned_admin",
            User.Role.ADMIN,
        )
        self.client.force_login(unassigned_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["no_business_access"])
        self.assertContains(response, "No Business Access")

    def test_inactive_membership_does_not_grant_access(self):
        unassigned_admin = self.create_user(
            "inactive_membership_admin",
            User.Role.ADMIN,
        )
        self.add_membership(
            unassigned_admin,
            self.business,
            BusinessMembership.Role.ADMIN,
            is_active=False,
        )
        self.client.force_login(unassigned_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["no_business_access"])

    def test_user_cannot_select_unassigned_business(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            self.url,
            {"business": self.other_business.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["business"], self.business)

    def test_user_can_select_another_assigned_business(self):
        second_business = Business.objects.create(
            name="Second Assigned Clinic",
        )
        self.add_membership(
            self.admin,
            second_business,
            BusinessMembership.Role.ADMIN,
        )
        self.client.force_login(self.admin)

        response = self.client.get(
            self.url,
            {"business": second_business.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["business"], second_business)

    # --------------------------------------------------
    # DATE FILTERS
    # --------------------------------------------------

    def test_dashboard_uses_current_month_and_today_by_default(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["start_date"],
            self.today.replace(day=1).isoformat(),
        )
        self.assertEqual(
            response.context["end_date"],
            self.today.isoformat(),
        )

    def test_invalid_dates_fall_back_to_defaults(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            self.url,
            {
                "start_date": "invalid",
                "end_date": "invalid",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["start_date"],
            self.today.replace(day=1).isoformat(),
        )
        self.assertEqual(
            response.context["end_date"],
            self.today.isoformat(),
        )

    def test_reversed_dates_are_swapped(self):
        self.client.force_login(self.admin)

        earlier = self.today - timedelta(days=5)
        later = self.today - timedelta(days=2)

        response = self.client.get(
            self.url,
            {
                "start_date": later.isoformat(),
                "end_date": earlier.isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["start_date"],
            earlier.isoformat(),
        )
        self.assertEqual(
            response.context["end_date"],
            later.isoformat(),
        )

    # --------------------------------------------------
    # DASHBOARD METRICS
    # --------------------------------------------------

    def test_dashboard_calculates_visit_and_queue_metrics(self):
        completed_visit = self.create_visit()
        cancelled_visit = self.create_visit(
            status=Visit.Status.CANCELLED,
        )
        waiting_visit = self.create_visit(
            status=Visit.Status.WAITING,
        )

        self.create_ticket(
            completed_visit,
            1,
            QueueTicket.Status.COMPLETED,
            self.counter,
        )
        self.create_ticket(
            waiting_visit,
            2,
            QueueTicket.Status.WAITING,
        )
        self.create_ticket(
            cancelled_visit,
            3,
            QueueTicket.Status.NO_SHOW,
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_visits"], 3)
        self.assertEqual(response.context["completed_visits"], 1)
        self.assertEqual(response.context["cancelled_visits"], 1)
        self.assertEqual(response.context["waiting_tickets"], 1)
        self.assertEqual(response.context["no_show_tickets"], 1)
        self.assertEqual(
            response.context["department_rows"][0]["total_visits"],
            3,
        )
        self.assertEqual(
            response.context["counter_rows"][0]["total_tickets"],
            1,
        )

    def test_dashboard_calculates_average_durations(self):
        visit = self.create_visit()
        ticket = self.create_ticket(
            visit,
            10,
            QueueTicket.Status.COMPLETED,
            self.counter,
        )

        now = timezone.now()

        QueueTicket.objects.filter(pk=ticket.pk).update(
            created_at=now - timedelta(minutes=30),
            called_at=now - timedelta(minutes=20),
            service_started_at=now - timedelta(minutes=15),
            completed_at=now - timedelta(minutes=5),
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["average_wait_minutes"], 10)
        self.assertEqual(response.context["average_service_minutes"], 10)

    def test_dashboard_calculates_payment_metrics(self):
        approved_visit = self.create_visit()
        pending_visit = self.create_visit()
        rejected_visit = self.create_visit()
        not_required_visit = self.create_visit()

        self.create_invoice(
            approved_visit,
            Invoice.PaymentStatus.APPROVED,
            "500.00",
        )
        self.create_invoice(
            pending_visit,
            Invoice.PaymentStatus.PENDING,
            "300.00",
        )
        self.create_invoice(
            rejected_visit,
            Invoice.PaymentStatus.REJECTED,
            "200.00",
        )
        self.create_invoice(
            not_required_visit,
            Invoice.PaymentStatus.NOT_REQUIRED,
            "0.00",
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["approved_revenue"],
            Decimal("500.00"),
        )
        self.assertEqual(response.context["approved_payment_count"], 1)
        self.assertEqual(response.context["pending_payment_count"], 1)
        self.assertEqual(response.context["rejected_payment_count"], 1)

    def test_dashboard_calculates_escalation_metrics(self):
        self.create_escalation(
            self.business,
            Escalation.Status.OPEN,
        )
        self.create_escalation(
            self.business,
            Escalation.Status.IN_REVIEW,
        )
        self.create_escalation(
            self.business,
            Escalation.Status.RESOLVED,
        )
        self.create_escalation(
            self.business,
            Escalation.Status.REJECTED,
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["escalation_counts"],
            {
                "total": 4,
                "open": 1,
                "in_review": 1,
                "resolved": 1,
                "rejected": 1,
            },
        )

    # --------------------------------------------------
    # BUSINESS DATA ISOLATION
    # --------------------------------------------------

    def test_other_business_visits_are_not_included(self):
        self.create_visit(self.business)
        self.create_visit(self.other_business)

        self.client.force_login(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_visits"], 1)

    def test_other_business_invoices_are_not_included(self):
        own_visit = self.create_visit(self.business)
        other_visit = self.create_visit(self.other_business)

        self.create_invoice(
            own_visit,
            Invoice.PaymentStatus.APPROVED,
            "500.00",
        )
        self.create_invoice(
            other_visit,
            Invoice.PaymentStatus.APPROVED,
            "9000.00",
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(
            response.context["approved_revenue"],
            Decimal("500.00"),
        )

    def test_other_business_escalations_are_not_included(self):
        self.create_escalation(
            self.business,
            Escalation.Status.OPEN,
        )
        self.create_escalation(
            self.other_business,
            Escalation.Status.OPEN,
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(
            response.context["escalation_counts"]["total"],
            1,
        )

    # --------------------------------------------------
    # EMPTY DASHBOARD
    # --------------------------------------------------

    def test_dashboard_renders_when_business_has_no_activity(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_visits"], 0)
        self.assertEqual(response.context["completed_visits"], 0)
        self.assertEqual(response.context["waiting_tickets"], 0)
        self.assertEqual(response.context["no_show_tickets"], 0)
        self.assertEqual(response.context["approved_revenue"], 0)
        self.assertEqual(response.context["escalation_counts"]["total"], 0)

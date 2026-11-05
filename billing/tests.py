
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import Invoice, PaymentAudit
from billing.services import (
    create_invoice_for_visit,
    submit_payment_reference,
    verify_payment,
)
from core.models import Business
from customers.models import CustomerProfile
from departments.models import Department, Service
from counters.models import Counter
from staff.models import StaffProfile
from visits.models import Visit
from queues.models import QueueTicket


class BillingSecurityTests(TestCase):

    def setUp(self):
        # Business.
        self.business = Business.objects.create(
            name="Billing Test Clinic",
            business_type=Business.BusinessType.CLINIC,
            phone="9876543210",
            address="Kolkata",
            upi_id="clinic@upi",
            upi_payee_name="Billing Test Clinic",
            currency="INR",
            is_active=True,
        )

        # Department and service.
        self.department = Department.objects.create(
            business=self.business,
            name="General Medicine",
            code="BILL",
            is_active=True,
        )

        self.service = Service.objects.create(
            department=self.department,
            name="Consultation",
            estimated_duration=15,
            fee=Decimal("300.00"),
            is_active=True,
        )

        # Customers.
        self.customer_one = User.objects.create_user(
            username="billing_customer_one",
            email="billingcustomer1@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
            is_active=True,
        )

        self.customer_two = User.objects.create_user(
            username="billing_customer_two",
            email="billingcustomer2@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
            is_active=True,
        )

        self.profile_one = CustomerProfile.objects.create(
            user=self.customer_one,
        )

        self.profile_two = CustomerProfile.objects.create(
            user=self.customer_two,
        )

        # Staff.
        self.staff_user = User.objects.create_user(
            username="billing_staff_one",
            email="billingstaff1@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
            is_active=True,
        )

        self.other_staff = User.objects.create_user(
            username="billing_staff_two",
            email="billingstaff2@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
            is_active=True,
        )

        self.staff_profile = StaffProfile.objects.create(
            user=self.staff_user,
            employee_id="BILL-EMP-001",
            department=self.department,
            is_active_employee=True,
        )

        StaffProfile.objects.create(
            user=self.other_staff,
            employee_id="BILL-EMP-002",
            department=self.department,
            is_active_employee=True,
        )

        # Active counter assigned only to the first staff member.
        self.counter = Counter.objects.create(
            department=self.department,
            name="Billing Counter",
            code="BILL1",
            is_active=True,
        )

        self.counter.assigned_staff.add(self.staff_user)

        # Completed visits.
        self.visit_one = Visit.objects.create(
            business=self.business,
            customer=self.profile_one,
            department=self.department,
            service=self.service,
            status=Visit.Status.COMPLETED,
        )

        self.visit_two = Visit.objects.create(
            business=self.business,
            customer=self.profile_two,
            department=self.department,
            service=self.service,
            status=Visit.Status.COMPLETED,
        )

        # Queue tickets.
        self.ticket_one = QueueTicket.objects.create(
            visit=self.visit_one,
            business=self.business,
            department=self.department,
            counter=self.counter,
            queue_date=timezone.localdate(),
            token_number=1,
            status=QueueTicket.Status.COMPLETED,
        )

        self.ticket_two = QueueTicket.objects.create(
            visit=self.visit_two,
            business=self.business,
            department=self.department,
            counter=self.counter,
            queue_date=timezone.localdate(),
            token_number=2,
            status=QueueTicket.Status.COMPLETED,
        )

        # Create invoices using the actual billing service.
        self.invoice_one, created_one = create_invoice_for_visit(
            self.visit_one,
            self.staff_user,
        )

        self.invoice_two, created_two = create_invoice_for_visit(
            self.visit_two,
            self.staff_user,
        )

        self.assertTrue(created_one)
        self.assertTrue(created_two)

    # --------------------------------------------------
    # CUSTOMER INVOICE ACCESS
    # --------------------------------------------------

    def test_customer_can_view_own_invoice_list(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse("billing:customer_invoices")
        )

        self.assertEqual(response.status_code, 200)

        invoices = list(response.context["invoices"])

        self.assertIn(self.invoice_one, invoices)
        self.assertNotIn(self.invoice_two, invoices)

    def test_customer_can_view_own_invoice_detail(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "billing:invoice_detail",
                kwargs={"invoice_id": self.invoice_one.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["invoice"].pk,
            self.invoice_one.pk,
        )

        self.assertIn("private", response["Cache-Control"])
        self.assertIn("no-store", response["Cache-Control"])

    def test_customer_cannot_view_another_customers_invoice(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "billing:invoice_detail",
                kwargs={"invoice_id": self.invoice_two.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_anonymous_user_is_redirected_from_invoice_detail(self):
        response = self.client.get(
            reverse(
                "billing:invoice_detail",
                kwargs={"invoice_id": self.invoice_one.pk},
            )
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    # --------------------------------------------------
    # PAYMENT REFERENCE SUBMISSION
    # --------------------------------------------------

    def test_customer_can_submit_own_payment_reference(self):
        self.client.force_login(self.customer_one)

        response = self.client.post(
            reverse(
                "billing:submit_payment",
                kwargs={"invoice_id": self.invoice_one.pk},
            ),
            {"reference": "UPI-TEST-12345"},
        )

        self.assertEqual(response.status_code, 302)

        self.invoice_one.refresh_from_db()

        self.assertEqual(
            self.invoice_one.transaction_reference,
            "UPI-TEST-12345",
        )

        self.assertEqual(
            self.invoice_one.payment_status,
            Invoice.PaymentStatus.PENDING,
        )

        self.assertTrue(
            PaymentAudit.objects.filter(
                invoice=self.invoice_one,
                actor=self.customer_one,
                action=PaymentAudit.Action.REFERENCE_SUBMITTED,
            ).exists()
        )

    def test_customer_cannot_submit_reference_for_another_customer(self):
        self.client.force_login(self.customer_one)

        response = self.client.post(
            reverse(
                "billing:submit_payment",
                kwargs={"invoice_id": self.invoice_two.pk},
            ),
            {"reference": "UPI-UNAUTHORIZED-123"},
        )

        self.assertEqual(response.status_code, 404)

        self.invoice_two.refresh_from_db()

        self.assertEqual(
            self.invoice_two.transaction_reference,
            "",
        )

    def test_inactive_customer_cannot_submit_payment_reference(self):
        self.customer_one.is_active = False
        self.customer_one.save(update_fields=["is_active"])

        with self.assertRaises(ValueError):
            submit_payment_reference(
                invoice_id=self.invoice_one.pk,
                customer=self.customer_one,
                reference="UPI-INACTIVE-123",
            )

    # --------------------------------------------------
    # STAFF PAYMENT ACCESS
    # --------------------------------------------------

    def test_assigned_staff_can_view_pending_payments(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("billing:staff_payments")
        )

        self.assertEqual(response.status_code, 200)

        invoices = list(response.context["invoices"])

        self.assertIn(self.invoice_one, invoices)
        self.assertIn(self.invoice_two, invoices)

    def test_unassigned_staff_cannot_verify_payment(self):
        self.invoice_one.transaction_reference = "UPI-TEST-456"
        self.invoice_one.save(
            update_fields=["transaction_reference"]
        )

        self.client.force_login(self.other_staff)

        response = self.client.post(
            reverse(
                "billing:payment_verification",
                kwargs={"invoice_id": self.invoice_one.pk},
            ),
            {
                "action": "approve",
                "note": "Payment verified",
            },
        )

        self.assertEqual(response.status_code, 404)

        self.invoice_one.refresh_from_db()

        self.assertEqual(
            self.invoice_one.payment_status,
            Invoice.PaymentStatus.PENDING,
        )

    def test_inactive_employee_cannot_verify_payment(self):
        self.invoice_one.transaction_reference = "UPI-TEST-789"
        self.invoice_one.save(
            update_fields=["transaction_reference"]
        )

        self.staff_profile.is_active_employee = False
        self.staff_profile.save(
            update_fields=["is_active_employee"]
        )

        self.client.force_login(self.staff_user)

        response = self.client.post(
            reverse(
                "billing:payment_verification",
                kwargs={"invoice_id": self.invoice_one.pk},
            ),
            {
                "action": "approve",
                "note": "Payment verified",
            },
        )

        self.assertEqual(response.status_code, 404)

        self.invoice_one.refresh_from_db()

        self.assertEqual(
            self.invoice_one.payment_status,
            Invoice.PaymentStatus.PENDING,
        )

    # --------------------------------------------------
    # PAYMENT VERIFICATION AND AUDIT
    # --------------------------------------------------

    def test_assigned_staff_can_approve_payment(self):
        submit_payment_reference(
            invoice_id=self.invoice_one.pk,
            customer=self.customer_one,
            reference="UPI-APPROVE-123",
        )

        self.client.force_login(self.staff_user)

        response = self.client.post(
            reverse(
                "billing:payment_verification",
                kwargs={"invoice_id": self.invoice_one.pk},
            ),
            {
                "action": "approve",
                "note": "Payment confirmed in merchant account.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.invoice_one.refresh_from_db()

        self.assertEqual(
            self.invoice_one.payment_status,
            Invoice.PaymentStatus.APPROVED,
        )

        self.assertEqual(
            self.invoice_one.approved_by,
            self.staff_user,
        )

        self.assertIsNotNone(self.invoice_one.approved_at)

        self.assertTrue(
            PaymentAudit.objects.filter(
                invoice=self.invoice_one,
                actor=self.staff_user,
                action=PaymentAudit.Action.PAYMENT_APPROVED,
            ).exists()
        )

    def test_rejected_payment_can_be_resubmitted(self):
        submit_payment_reference(
            invoice_id=self.invoice_one.pk,
            customer=self.customer_one,
            reference="UPI-REJECT-123",
        )

        rejected_invoice = verify_payment(
            invoice_id=self.invoice_one.pk,
            verified_by=self.staff_user,
            approve=False,
            note="Payment not found.",
        )

        self.assertEqual(
            rejected_invoice.payment_status,
            Invoice.PaymentStatus.REJECTED,
        )

        resubmitted_invoice = submit_payment_reference(
            invoice_id=self.invoice_one.pk,
            customer=self.customer_one,
            reference="UPI-RESUBMIT-456",
        )

        self.assertEqual(
            resubmitted_invoice.payment_status,
            Invoice.PaymentStatus.PENDING,
        )

        self.assertEqual(
            resubmitted_invoice.transaction_reference,
            "UPI-RESUBMIT-456",
        )

        self.assertIsNone(resubmitted_invoice.rejected_by)
        self.assertIsNone(resubmitted_invoice.rejected_at)

    # --------------------------------------------------
    # PRIVATE INVOICE PDF
    # --------------------------------------------------

    def test_pending_invoice_pdf_is_not_available(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "billing:invoice_pdf",
                kwargs={"invoice_id": self.invoice_one.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_approved_invoice_pdf_is_available_only_to_owner(self):
        submit_payment_reference(
            invoice_id=self.invoice_one.pk,
            customer=self.customer_one,
            reference="UPI-PDF-123",
        )

        verify_payment(
            invoice_id=self.invoice_one.pk,
            verified_by=self.staff_user,
            approve=True,
            note="Payment confirmed.",
        )

        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "billing:invoice_pdf",
                kwargs={"invoice_id": self.invoice_one.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/pdf",
        )
        self.assertIn(
            "attachment",
            response["Content-Disposition"],
        )
        self.assertTrue(response.content.startswith(b"%PDF"))

        self.assertIn("no-store", response["Cache-Control"])

    def test_customer_cannot_download_another_customers_approved_pdf(self):
        submit_payment_reference(
            invoice_id=self.invoice_two.pk,
            customer=self.customer_two,
            reference="UPI-PDF-456",
        )

        verify_payment(
            invoice_id=self.invoice_two.pk,
            verified_by=self.staff_user,
            approve=True,
            note="Payment confirmed.",
        )

        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "billing:invoice_pdf",
                kwargs={"invoice_id": self.invoice_two.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

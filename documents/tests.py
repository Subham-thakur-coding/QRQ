
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Business
from customers.models import CustomerProfile
from departments.models import Department, Service
from counters.models import Counter
from staff.models import StaffProfile
from visits.models import Visit
from queues.models import QueueTicket
from documents.models import CustomerDocument


User = get_user_model()


class CustomerDocumentSecurityTests(TestCase):

    def setUp(self):
        # Business, department and service.
        self.business = Business.objects.create(
            name="Document Test Clinic",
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
            name="Consultation",
            estimated_duration=15,
            fee=300,
            is_active=True,
        )

        # Customers.
        self.customer_one = User.objects.create_user(
            username="document_customer_one",
            email="doccustomer1@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
            is_active=True,
        )

        self.customer_two = User.objects.create_user(
            username="document_customer_two",
            email="doccustomer2@test.com",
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
            username="document_staff_one",
            email="docstaff1@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
            is_active=True,
        )

        self.other_staff = User.objects.create_user(
            username="document_staff_two",
            email="docstaff2@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
            is_active=True,
        )

        self.staff_profile = StaffProfile.objects.create(
            user=self.staff_user,
            employee_id="DOC-EMP-001",
            department=self.department,
            is_active_employee=True,
        )

        StaffProfile.objects.create(
            user=self.other_staff,
            employee_id="DOC-EMP-002",
            department=self.department,
            is_active_employee=True,
        )

        # Counter assigned only to the first staff member.
        self.counter = Counter.objects.create(
            department=self.department,
            name="Document Counter",
            code="DOC1",
            is_active=True,
        )

        self.counter.assigned_staff.add(self.staff_user)

        # Visits.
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

        # Valid PDF content.
        self.pdf_content = (
            b"%PDF-1.4\nTest document content\n%%EOF"
        )

        # Customer One document.
        self.document_one = CustomerDocument.objects.create(
            visit=self.visit_one,
            uploaded_by=self.staff_user,
            title="Customer One Report",
            document_type=CustomerDocument.DocumentType.LAB_REPORT,
            file=SimpleUploadedFile(
                "customer_one_report.pdf",
                self.pdf_content,
                content_type="application/pdf",
            ),
            original_filename="customer_one_report.pdf",
        )

        # Register automatic file cleanup.
        self.addCleanup(
            self.document_one.file.storage.delete,
            self.document_one.file.name,
        )

        # Customer Two document.
        self.document_two = CustomerDocument.objects.create(
            visit=self.visit_two,
            uploaded_by=self.staff_user,
            title="Customer Two Report",
            document_type=CustomerDocument.DocumentType.LAB_REPORT,
            file=SimpleUploadedFile(
                "customer_two_report.pdf",
                self.pdf_content,
                content_type="application/pdf",
            ),
            original_filename="customer_two_report.pdf",
        )

        # Register automatic file cleanup.
        self.addCleanup(
            self.document_two.file.storage.delete,
            self.document_two.file.name,
        )

    def test_customer_can_download_own_document(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "documents:download",
                kwargs={"document_id": self.document_one.pk},
            )
        )

        # Save the file handle before consuming the response.
        file_handle = response.file_to_stream

        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response["Content-Type"],
                "application/pdf",
            )
            self.assertEqual(
                response["X-Content-Type-Options"],
                "nosniff",
            )
            self.assertIn("no-store", response["Cache-Control"])
            self.assertTrue(
                response["Content-Disposition"].startswith(
                    "attachment"
                )
            )

            content = b"".join(response.streaming_content)
            self.assertEqual(content, self.pdf_content)

        finally:
            if file_handle is not None:
                file_handle.close()

    def test_customer_cannot_download_another_customers_document(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse(
                "documents:download",
                kwargs={"document_id": self.document_two.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_customer_document_list_contains_only_own_documents(self):
        self.client.force_login(self.customer_one)

        response = self.client.get(
            reverse("documents:customer_documents")
        )

        self.assertEqual(response.status_code, 200)

        visible_documents = list(
            response.context["documents"]
        )

        self.assertIn(self.document_one, visible_documents)
        self.assertNotIn(self.document_two, visible_documents)

    def test_assigned_active_staff_can_download_document(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse(
                "documents:download",
                kwargs={"document_id": self.document_one.pk},
            )
        )

        # Save the file handle before consuming the response.
        file_handle = response.file_to_stream

        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response["Content-Type"],
                "application/pdf",
            )

            content = b"".join(response.streaming_content)
            self.assertEqual(content, self.pdf_content)

        finally:
            if file_handle is not None:
                file_handle.close()

    def test_unassigned_staff_cannot_download_document(self):
        self.client.force_login(self.other_staff)

        response = self.client.get(
            reverse(
                "documents:download",
                kwargs={"document_id": self.document_one.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_employee_cannot_download_document(self):
        self.staff_profile.is_active_employee = False

        self.staff_profile.save(
            update_fields=["is_active_employee"]
        )

        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse(
                "documents:download",
                kwargs={"document_id": self.document_one.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_anonymous_user_is_redirected_from_document_download(self):
        response = self.client.get(
            reverse(
                "documents:download",
                kwargs={"document_id": self.document_one.pk},
            )
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

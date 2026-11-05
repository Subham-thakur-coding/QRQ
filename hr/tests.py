
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.models import Business, BusinessMembership
from departments.models import Department
from hr.models import PayrollRecord, SalaryStructure
from hr.services import get_working_dates, recalculate_draft_payroll
from staff.models import Attendance, StaffProfile


# ============================================================
# PAYROLL STATUS WORKFLOW TESTS
# ============================================================

class PayrollStatusWorkflowTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.business = Business.objects.create(
            name="Payroll Test Clinic",
        )

        cls.admin = get_user_model().objects.create_user(
            username="payroll_test_admin",
            email="payroll_admin@test.com",
            password="TestPassword123!",
            role=User.Role.ADMIN,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.admin,
            role=BusinessMembership.Role.ADMIN,
            is_active=True,
        )

        cls.owner = get_user_model().objects.create_user(
            username="payroll_test_owner",
            email="payroll_owner@test.com",
            password="TestPassword123!",
            role=User.Role.OWNER,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

        cls.hr_user = get_user_model().objects.create_user(
            username="payroll_test_hr",
            email="payroll_hr@test.com",
            password="TestPassword123!",
            role=User.Role.HR,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.hr_user,
            role=BusinessMembership.Role.HR,
            is_active=True,
        )

        cls.department = Department.objects.create(
            business=cls.business,
            name="General Medicine",
            code="GEN",
        )

        cls.staff_user = get_user_model().objects.create_user(
            username="payroll_test_staff",
            email="payroll_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.employee = StaffProfile.objects.create(
            user=cls.staff_user,
            employee_id="EMP-TEST-001",
            department=cls.department,
            designation="Test Employee",
        )

        cls.payroll = PayrollRecord.objects.create(
            business=cls.business,
            employee=cls.employee,
            year=2026,
            month=9,
            basic_salary="15000.00",
            house_rent_allowance="3000.00",
            transport_allowance="1000.00",
            other_allowances="1000.00",
            gross_salary="20000.00",
            net_salary="20000.00",
            created_by=cls.admin,
            status=PayrollRecord.Status.DRAFT,
        )

        cls.payroll_url = reverse(
            "hr:payroll_update_status",
            kwargs={"payroll_id": cls.payroll.pk},
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def post_payroll_action(self, action, payroll_url=None):

        url = payroll_url or self.payroll_url

        if "?" not in url:
            url = f"{url}?business={self.business.pk}"

        return self.client.post(
            url,
            {
                "action": action,
            },
        )

    def test_draft_payroll_can_be_approved(self):

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.APPROVED,
        )

        self.assertEqual(
            self.payroll.approved_by,
            self.admin,
        )

        self.assertIsNotNone(self.payroll.approved_at)

    def test_approved_payroll_can_be_marked_paid(self):

        self.payroll.status = PayrollRecord.Status.APPROVED
        self.payroll.approved_by = self.admin
        self.payroll.approved_at = timezone.now()
        self.payroll.save()

        self.client.force_login(self.owner)

        response = self.post_payroll_action("mark_paid")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.PAID,
        )

        self.assertIsNotNone(self.payroll.paid_at)

    def test_admin_cannot_mark_approved_payroll_paid(self):

        self.payroll.status = PayrollRecord.Status.APPROVED
        self.payroll.approved_by = self.admin
        self.payroll.approved_at = timezone.now()
        self.payroll.save()

        self.client.force_login(self.admin)

        response = self.post_payroll_action("mark_paid")

        self.assertEqual(response.status_code, 403)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.APPROVED,
        )

        self.assertIsNone(self.payroll.paid_at)

    def test_hr_cannot_approve_draft_payroll(self):

        self.client.force_login(self.hr_user)

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 403)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

    def test_hr_cannot_access_payroll_status_endpoint(self):

        self.client.force_login(self.hr_user)

        response = self.post_payroll_action("mark_paid")

        self.assertEqual(response.status_code, 403)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

    def test_owner_can_approve_draft_payroll(self):

        self.client.force_login(self.owner)

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.APPROVED,
        )

        self.assertEqual(
            self.payroll.approved_by,
            self.owner,
        )

    def test_draft_payroll_cannot_be_marked_paid_directly(self):

        self.client.force_login(self.owner)

        response = self.post_payroll_action("mark_paid")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

        self.assertIsNone(self.payroll.paid_at)

    def test_approved_payroll_cannot_be_approved_again(self):

        self.payroll.status = PayrollRecord.Status.APPROVED
        self.payroll.approved_by = self.admin
        self.payroll.approved_at = timezone.now()
        self.payroll.save()

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.APPROVED,
        )

    def test_paid_payroll_cannot_be_approved_again(self):

        self.payroll.status = PayrollRecord.Status.PAID
        self.payroll.paid_at = timezone.now()
        self.payroll.save()

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.PAID,
        )

    def test_paid_payroll_cannot_be_marked_paid_again(self):

        self.payroll.status = PayrollRecord.Status.PAID
        self.payroll.paid_at = timezone.now()
        self.payroll.save()

        self.client.force_login(self.owner)

        response = self.post_payroll_action("mark_paid")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.PAID,
        )

    def test_customer_cannot_access_payroll_approval(self):

        customer = get_user_model().objects.create_user(
            username="payroll_test_customer",
            email="payroll_customer@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
        )

        self.client.force_login(customer)

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 403)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

    def test_staff_cannot_access_payroll_approval(self):

        self.client.force_login(self.staff_user)

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 403)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

    def test_admin_without_membership_cannot_approve_payroll(self):

        unauthorized_admin = get_user_model().objects.create_user(
            username="payroll_other_admin",
            email="payroll_other_admin@test.com",
            password="TestPassword123!",
            role=User.Role.ADMIN,
        )

        self.client.force_login(unauthorized_admin)

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

    def test_inactive_membership_cannot_approve_payroll(self):

        membership = BusinessMembership.objects.get(
            business=self.business,
            user=self.admin,
        )

        membership.is_active = False
        membership.save(update_fields=["is_active"])

        response = self.post_payroll_action("approve")

        self.assertEqual(response.status_code, 302)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

    def test_admin_cannot_approve_another_business_payroll(self):

        another_business = Business.objects.create(
            name="Another Test Clinic",
        )

        another_department = Department.objects.create(
            business=another_business,
            name="Another Department",
            code="OTH",
        )

        another_staff_user = get_user_model().objects.create_user(
            username="another_test_staff",
            email="another_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        another_employee = StaffProfile.objects.create(
            user=another_staff_user,
            employee_id="EMP-TEST-002",
            department=another_department,
        )

        another_payroll = PayrollRecord.objects.create(
            business=another_business,
            employee=another_employee,
            year=2026,
            month=9,
            basic_salary="12000.00",
            house_rent_allowance="2000.00",
            transport_allowance="500.00",
            other_allowances="500.00",
            gross_salary="15000.00",
            net_salary="15000.00",
            created_by=self.admin,
            status=PayrollRecord.Status.DRAFT,
        )

        another_payroll_url = reverse(
            "hr:payroll_update_status",
            kwargs={"payroll_id": another_payroll.pk},
        )

        response = self.post_payroll_action(
            "approve",
            payroll_url=(
                f"{another_payroll_url}?business={self.business.pk}"
            ),
        )

        self.assertEqual(response.status_code, 404)

        another_payroll.refresh_from_db()

        self.assertEqual(
            another_payroll.status,
            PayrollRecord.Status.DRAFT,
        )

    def test_get_request_cannot_change_payroll_status(self):

        response = self.client.get(
            f"{self.payroll_url}?business={self.business.pk}"
        )

        self.assertEqual(response.status_code, 405)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )


# ============================================================
# DRAFT PAYROLL RECALCULATION TESTS
# ============================================================

class DraftPayrollRecalculationTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.business = Business.objects.create(
            name="Recalculation Test Clinic",
        )

        # Monday to Friday.
        cls.business.working_days = [0, 1, 2, 3, 4]
        cls.business.save(update_fields=["working_days"])

        cls.admin = get_user_model().objects.create_user(
            username="recalc_test_admin",
            email="recalc_admin@test.com",
            password="TestPassword123!",
            role=User.Role.ADMIN,
        )

        cls.department = Department.objects.create(
            business=cls.business,
            name="Recalculation Department",
            code="REC",
        )

        cls.employee_user = get_user_model().objects.create_user(
            username="recalc_test_staff",
            email="recalc_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.employee = StaffProfile.objects.create(
            user=cls.employee_user,
            employee_id="EMP-RECALC-001",
            department=cls.department,
            designation="Test Employee",
        )

        cls.payroll = PayrollRecord.objects.create(
            business=cls.business,
            employee=cls.employee,
            year=2026,
            month=9,
            basic_salary="10000.00",
            house_rent_allowance="1000.00",
            transport_allowance="500.00",
            other_allowances="500.00",
            gross_salary="12000.00",
            net_salary="12000.00",
            created_by=cls.admin,
            status=PayrollRecord.Status.DRAFT,
        )

    def create_salary(
        self,
        employee,
        basic_salary="20000.00",
        effective_from=date(2020, 1, 1),
    ):

        return SalaryStructure.objects.create(
            business=self.business,
            employee=employee,
            basic_salary=basic_salary,
            house_rent_allowance="5000.00",
            transport_allowance="1000.00",
            other_allowances="0.00",
            fixed_deductions="1000.00",
            effective_from=effective_from,
            is_active=True,
        )

    def create_employee(self, employee_id):

        user = get_user_model().objects.create_user(
            username=employee_id.lower(),
            email=f"{employee_id.lower()}@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        return StaffProfile.objects.create(
            user=user,
            employee_id=employee_id,
            department=self.department,
        )

    def create_payroll(self, employee, status):

        return PayrollRecord.objects.create(
            business=self.business,
            employee=employee,
            year=2026,
            month=9,
            basic_salary="10000.00",
            house_rent_allowance="1000.00",
            transport_allowance="500.00",
            other_allowances="500.00",
            gross_salary="12000.00",
            net_salary="12000.00",
            created_by=self.admin,
            status=status,
        )

    def test_draft_payroll_is_recalculated_using_current_salary(self):

        self.create_salary(self.employee)

        scheduled_dates = get_working_dates(
            date(2026, 9, 1),
            date(2026, 9, 30),
            self.business.working_days,
        )

        first_working_date = min(scheduled_dates)

        Attendance.objects.create(
            employee=self.employee,
            date=first_working_date,
            check_in=timezone.now(),
        )

        result = recalculate_draft_payroll(
            business=self.business,
            year=2026,
            month=9,
        )

        self.payroll.refresh_from_db()

        self.assertEqual(result["updated"], 1)
        self.assertEqual(result["skipped"], 0)

        self.assertEqual(
            self.payroll.basic_salary,
            Decimal("20000.00"),
        )

        self.assertEqual(
            self.payroll.house_rent_allowance,
            Decimal("5000.00"),
        )

        self.assertEqual(
            self.payroll.gross_salary,
            Decimal("26000.00"),
        )

        self.assertEqual(self.payroll.present_days, 1)

        self.assertEqual(
            self.payroll.absent_days,
            self.payroll.scheduled_working_days - 1,
        )

        self.assertEqual(
            self.payroll.status,
            PayrollRecord.Status.DRAFT,
        )

        # Existing payroll must be updated, not duplicated.
        self.assertEqual(
            PayrollRecord.objects.filter(
                business=self.business,
                year=2026,
                month=9,
            ).count(),
            1,
        )

    def test_approved_and_paid_payroll_are_never_modified(self):

        self.create_salary(self.employee)

        approved_employee = self.create_employee("EMP-RECALC-002")
        paid_employee = self.create_employee("EMP-RECALC-003")

        self.create_salary(approved_employee)
        self.create_salary(paid_employee)

        approved_payroll = self.create_payroll(
            approved_employee,
            PayrollRecord.Status.APPROVED,
        )

        paid_payroll = self.create_payroll(
            paid_employee,
            PayrollRecord.Status.PAID,
        )

        result = recalculate_draft_payroll(
            business=self.business,
            year=2026,
            month=9,
        )

        self.assertEqual(result["updated"], 1)
        self.assertEqual(result["skipped"], 0)

        approved_payroll.refresh_from_db()
        paid_payroll.refresh_from_db()

        self.assertEqual(
            approved_payroll.status,
            PayrollRecord.Status.APPROVED,
        )

        self.assertEqual(
            approved_payroll.basic_salary,
            Decimal("10000.00"),
        )

        self.assertEqual(
            paid_payroll.status,
            PayrollRecord.Status.PAID,
        )

        self.assertEqual(
            paid_payroll.basic_salary,
            Decimal("10000.00"),
        )

    def test_missing_salary_structure_is_skipped(self):

        result = recalculate_draft_payroll(
            business=self.business,
            year=2026,
            month=9,
        )

        self.payroll.refresh_from_db()

        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["skipped"], 1)

        self.assertEqual(
            self.payroll.basic_salary,
            Decimal("10000.00"),
        )

    def test_employee_with_future_salary_effective_date_is_skipped(self):

        self.create_salary(
            self.employee,
            effective_from=date(2026, 10, 1),
        )

        result = recalculate_draft_payroll(
            business=self.business,
            year=2026,
            month=9,
        )

        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["skipped"], 1)

        self.payroll.refresh_from_db()

        self.assertEqual(
            self.payroll.basic_salary,
            Decimal("10000.00"),
        )

    def test_future_month_recalculation_is_rejected(self):

        with self.assertRaises(ValidationError):
            recalculate_draft_payroll(
                business=self.business,
                year=2027,
                month=1,
            )

    def test_recalculation_is_rejected_without_working_days(self):

        self.business.working_days = []
        self.business.save(update_fields=["working_days"])

        with self.assertRaises(ValidationError):
            recalculate_draft_payroll(
                business=self.business,
                year=2026,
                month=9,
            )


# ============================================================
# EMPLOYEE MANAGEMENT PERMISSION TESTS
# ============================================================

class EmployeeManagementPermissionTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.business = Business.objects.create(
            name="Employee Permission Test Clinic",
        )

        cls.department = Department.objects.create(
            business=cls.business,
            name="Reception",
            code="REC",
        )

        cls.hr_user = get_user_model().objects.create_user(
            username="employee_test_hr",
            email="employee_hr@test.com",
            password="TestPassword123!",
            role=User.Role.HR,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.hr_user,
            role=BusinessMembership.Role.HR,
            is_active=True,
        )

        cls.admin = get_user_model().objects.create_user(
            username="employee_test_admin",
            email="employee_admin@test.com",
            password="TestPassword123!",
            role=User.Role.ADMIN,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.admin,
            role=BusinessMembership.Role.ADMIN,
            is_active=True,
        )

        cls.owner = get_user_model().objects.create_user(
            username="employee_test_owner",
            email="employee_owner@test.com",
            password="TestPassword123!",
            role=User.Role.OWNER,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

    def employee_create_url(self, business=None):

        business = business or self.business

        return (
            f"{reverse('hr:employee_create')}"
            f"?business={business.pk}"
        )

    def valid_employee_data(self, username, email):

        return {
            "username": username,
            "email": email,
            "phone_number": "9876543210",
            "password1": "Secure!EmployeePass927",
            "password2": "Secure!EmployeePass927",
            "department": str(self.department.pk),
            "designation": "Receptionist",
            "joining_date": "2026-11-05",
            "counters": [],
        }

    def test_hr_can_create_staff_employee(self):

        self.client.force_login(self.hr_user)

        response = self.client.post(
            self.employee_create_url(),
            self.valid_employee_data(
                "hr_created_employee",
                "hr_created_employee@test.com",
            ),
        )

        self.assertEqual(response.status_code, 302)

        employee_user = get_user_model().objects.get(
            username="hr_created_employee",
        )

        self.assertEqual(
            employee_user.role,
            User.Role.STAFF,
        )

        self.assertTrue(
            StaffProfile.objects.filter(
                user=employee_user,
                department=self.department,
            ).exists()
        )

    def test_admin_can_create_staff_employee(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.employee_create_url(),
            self.valid_employee_data(
                "admin_created_employee",
                "admin_created_employee@test.com",
            ),
        )

        self.assertEqual(response.status_code, 302)

        employee_user = get_user_model().objects.get(
            username="admin_created_employee",
        )

        self.assertEqual(
            employee_user.role,
            User.Role.STAFF,
        )

        self.assertTrue(
            StaffProfile.objects.filter(
                user=employee_user,
                department=self.department,
            ).exists()
        )

    def test_owner_cannot_create_employee(self):

        self.client.force_login(self.owner)

        response = self.client.post(
            self.employee_create_url(),
            self.valid_employee_data(
                "owner_created_employee",
                "owner_created_employee@test.com",
            ),
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            get_user_model().objects.filter(
                username="owner_created_employee",
            ).exists()
        )

    def test_hr_cannot_create_employee_for_unassigned_business(self):

        another_business = Business.objects.create(
            name="Another Employee Test Clinic",
        )

        another_department = Department.objects.create(
            business=another_business,
            name="Other Reception",
            code="OREC",
        )

        self.client.force_login(self.hr_user)

        data = self.valid_employee_data(
            "unauthorized_business_employee",
            "unauthorized_business_employee@test.com",
        )

        data["department"] = str(another_department.pk)

        response = self.client.post(
            self.employee_create_url(another_business),
            data,
        )

        self.assertEqual(response.status_code, 302)

        self.assertFalse(
            get_user_model().objects.filter(
                username="unauthorized_business_employee",
            ).exists()
        )

    def test_owner_can_view_employee_list_without_add_button(self):

        self.client.force_login(self.owner)

        response = self.client.get(
            f"{reverse('hr:employee_list')}?business={self.business.pk}"
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotContains(response, "+ Add Employee")
        self.assertNotContains(response, "+ Add First Employee")

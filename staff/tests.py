
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.models import Business, BusinessMembership
from departments.models import Department
from staff.models import Attendance, LeaveRequest, StaffProfile


UserModel = get_user_model()


# ============================================================
# SHARED TEST DATA
# ============================================================

class StaffTestDataMixin:

    @classmethod
    def setUpTestData(cls):

        cls.business = Business.objects.create(
            name="Staff Test Clinic",
        )

        cls.department = Department.objects.create(
            business=cls.business,
            name="General Medicine",
            code="STAFF-GEN",
        )

        cls.staff_user = UserModel.objects.create_user(
            username="attendance_staff",
            email="attendance_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.employee = StaffProfile.objects.create(
            user=cls.staff_user,
            employee_id="EMP-STAFF-001",
            department=cls.department,
            designation="Receptionist",
        )

        cls.other_staff_user = UserModel.objects.create_user(
            username="other_attendance_staff",
            email="other_attendance_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.other_employee = StaffProfile.objects.create(
            user=cls.other_staff_user,
            employee_id="EMP-STAFF-002",
            department=cls.department,
            designation="Assistant",
        )

        cls.admin = UserModel.objects.create_user(
            username="staff_test_admin",
            email="staff_test_admin@test.com",
            password="TestPassword123!",
            role=User.Role.ADMIN,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.admin,
            role=BusinessMembership.Role.ADMIN,
            is_active=True,
        )

        cls.customer = UserModel.objects.create_user(
            username="staff_test_customer",
            email="staff_test_customer@test.com",
            password="TestPassword123!",
            role=User.Role.CUSTOMER,
        )


# ============================================================
# STAFF ATTENDANCE WORKFLOW TESTS
# ============================================================

class AttendanceWorkflowTests(StaffTestDataMixin, TestCase):

    def setUp(self):
        self.client.force_login(self.staff_user)

        self.attendance_url = reverse("staff:attendance")
        self.check_in_url = reverse("staff:check_in")
        self.check_out_url = reverse("staff:check_out")

    def test_staff_can_view_own_attendance_page(self):

        response = self.client.get(self.attendance_url)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["employee"],
            self.employee,
        )

    def test_staff_attendance_history_contains_only_own_records(self):

        today = timezone.localdate()

        own_record = Attendance.objects.create(
            employee=self.employee,
            date=today,
            check_in=timezone.now(),
        )

        Attendance.objects.create(
            employee=self.other_employee,
            date=today,
            check_in=timezone.now(),
        )

        response = self.client.get(self.attendance_url)

        records = list(
            response.context["attendance_records"]
        )

        self.assertEqual(
            [record.pk for record in records],
            [own_record.pk],
        )

    def test_staff_can_check_in(self):

        response = self.client.post(self.check_in_url)

        self.assertEqual(response.status_code, 302)

        attendance = Attendance.objects.get(
            employee=self.employee,
            date=timezone.localdate(),
        )

        self.assertIsNotNone(attendance.check_in)
        self.assertIsNone(attendance.check_out)

    def test_duplicate_check_in_does_not_create_another_record(self):

        self.client.post(self.check_in_url)
        self.client.post(self.check_in_url)

        self.assertEqual(
            Attendance.objects.filter(
                employee=self.employee,
                date=timezone.localdate(),
            ).count(),
            1,
        )

    def test_get_request_cannot_check_in(self):

        response = self.client.get(self.check_in_url)

        self.assertEqual(response.status_code, 405)

        self.assertFalse(
            Attendance.objects.filter(
                employee=self.employee,
                date=timezone.localdate(),
            ).exists()
        )

    def test_staff_can_check_out_after_check_in(self):

        self.client.post(self.check_in_url)

        response = self.client.post(self.check_out_url)

        self.assertEqual(response.status_code, 302)

        attendance = Attendance.objects.get(
            employee=self.employee,
            date=timezone.localdate(),
        )

        self.assertIsNotNone(attendance.check_out)

        self.assertGreaterEqual(
            attendance.check_out,
            attendance.check_in,
        )

    def test_staff_cannot_check_out_without_checking_in(self):

        response = self.client.post(self.check_out_url)

        self.assertEqual(response.status_code, 302)

        self.assertFalse(
            Attendance.objects.filter(
                employee=self.employee,
                date=timezone.localdate(),
            ).exists()
        )

    def test_duplicate_check_out_does_not_change_existing_checkout(self):

        self.client.post(self.check_in_url)
        self.client.post(self.check_out_url)

        attendance = Attendance.objects.get(
            employee=self.employee,
            date=timezone.localdate(),
        )

        original_check_out = attendance.check_out

        self.client.post(self.check_out_url)

        attendance.refresh_from_db()

        self.assertEqual(
            attendance.check_out,
            original_check_out,
        )

    def test_get_request_cannot_check_out(self):

        response = self.client.get(self.check_out_url)

        self.assertEqual(response.status_code, 405)

    def test_anonymous_user_cannot_access_attendance(self):

        self.client.logout()

        response = self.client.get(self.attendance_url)

        self.assertEqual(response.status_code, 302)

    def test_customer_cannot_access_staff_attendance(self):

        self.client.force_login(self.customer)

        response = self.client.get(self.attendance_url)

        self.assertEqual(response.status_code, 403)

    def test_staff_cannot_access_attendance_management(self):

        self.client.force_login(self.staff_user)

        response = self.client.get(
            reverse("staff:attendance_management")
        )

        self.assertEqual(response.status_code, 403)


# ============================================================
# STAFF LEAVE REQUEST TESTS
# ============================================================

class StaffLeaveRequestTests(StaffTestDataMixin, TestCase):

    def setUp(self):
        self.client.force_login(self.staff_user)

        self.leave_list_url = reverse("staff:leave_list")
        self.leave_create_url = reverse("staff:leave_create")

        self.start_date = (
            timezone.localdate() + timedelta(days=5)
        )

        self.end_date = (
            timezone.localdate() + timedelta(days=6)
        )

    def valid_leave_data(self):

        return {
            "leave_type": LeaveRequest.LeaveType.CASUAL,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "reason": "Personal work",
        }

    def test_staff_can_submit_leave_request(self):

        response = self.client.post(
            self.leave_create_url,
            self.valid_leave_data(),
        )

        self.assertRedirects(
            response,
            self.leave_list_url,
        )

        leave = LeaveRequest.objects.get(
            employee=self.employee,
        )

        self.assertEqual(
            leave.status,
            LeaveRequest.Status.PENDING,
        )

        self.assertEqual(
            leave.leave_type,
            LeaveRequest.LeaveType.CASUAL,
        )

        self.assertEqual(
            leave.reason,
            "Personal work",
        )

    def test_leave_request_is_assigned_to_logged_in_employee(self):

        self.client.post(
            self.leave_create_url,
            self.valid_leave_data(),
        )

        leave = LeaveRequest.objects.get()

        self.assertEqual(
            leave.employee,
            self.employee,
        )

        self.assertNotEqual(
            leave.employee,
            self.other_employee,
        )

    def test_staff_cannot_submit_leave_starting_in_the_past(self):

        data = self.valid_leave_data()

        data["start_date"] = (
            timezone.localdate() - timedelta(days=1)
        ).isoformat()

        response = self.client.post(
            self.leave_create_url,
            data,
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            LeaveRequest.objects.exists()
        )

        self.assertIn(
            "start_date",
            response.context["form"].errors,
        )

    def test_leave_end_date_cannot_be_before_start_date(self):

        data = self.valid_leave_data()

        data["end_date"] = (
            self.start_date - timedelta(days=1)
        ).isoformat()

        response = self.client.post(
            self.leave_create_url,
            data,
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            LeaveRequest.objects.exists()
        )

        self.assertIn(
            "end_date",
            response.context["form"].errors,
        )

    def test_overlapping_pending_leave_request_is_rejected(self):

        LeaveRequest.objects.create(
            employee=self.employee,
            leave_type=LeaveRequest.LeaveType.CASUAL,
            start_date=self.start_date,
            end_date=self.end_date,
            reason="Existing request",
            status=LeaveRequest.Status.PENDING,
        )

        response = self.client.post(
            self.leave_create_url,
            self.valid_leave_data(),
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            LeaveRequest.objects.filter(
                employee=self.employee,
            ).count(),
            1,
        )

    def test_overlapping_approved_leave_request_is_rejected(self):

        LeaveRequest.objects.create(
            employee=self.employee,
            leave_type=LeaveRequest.LeaveType.CASUAL,
            start_date=self.start_date,
            end_date=self.end_date,
            reason="Approved request",
            status=LeaveRequest.Status.APPROVED,
        )

        self.client.post(
            self.leave_create_url,
            self.valid_leave_data(),
        )

        self.assertEqual(
            LeaveRequest.objects.filter(
                employee=self.employee,
            ).count(),
            1,
        )

    def test_rejected_leave_does_not_block_new_overlapping_request(self):

        LeaveRequest.objects.create(
            employee=self.employee,
            leave_type=LeaveRequest.LeaveType.CASUAL,
            start_date=self.start_date,
            end_date=self.end_date,
            reason="Rejected request",
            status=LeaveRequest.Status.REJECTED,
        )

        response = self.client.post(
            self.leave_create_url,
            self.valid_leave_data(),
        )

        self.assertRedirects(
            response,
            self.leave_list_url,
        )

        self.assertEqual(
            LeaveRequest.objects.filter(
                employee=self.employee,
            ).count(),
            2,
        )

    def test_staff_leave_history_contains_only_own_requests(self):

        own_leave = LeaveRequest.objects.create(
            employee=self.employee,
            leave_type=LeaveRequest.LeaveType.CASUAL,
            start_date=self.start_date,
            end_date=self.end_date,
            reason="My leave",
        )

        LeaveRequest.objects.create(
            employee=self.other_employee,
            leave_type=LeaveRequest.LeaveType.SICK,
            start_date=self.start_date,
            end_date=self.end_date,
            reason="Other employee leave",
        )

        response = self.client.get(self.leave_list_url)

        self.assertEqual(response.status_code, 200)

        requests = list(
            response.context["leave_requests"]
        )

        self.assertEqual(
            [item.pk for item in requests],
            [own_leave.pk],
        )

    def test_anonymous_user_cannot_access_leave_requests(self):

        self.client.logout()

        response = self.client.get(self.leave_list_url)

        self.assertEqual(response.status_code, 302)

    def test_customer_cannot_submit_leave_request(self):

        self.client.force_login(self.customer)

        response = self.client.post(
            self.leave_create_url,
            self.valid_leave_data(),
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            LeaveRequest.objects.exists()
        )


# ============================================================
# ADMIN / OWNER LEAVE MANAGEMENT TESTS
# ============================================================

class LeaveManagementWorkflowTests(StaffTestDataMixin, TestCase):

    @classmethod
    def setUpTestData(cls):

        super().setUpTestData()

        cls.other_business = Business.objects.create(
            name="Another Staff Test Clinic",
        )

        cls.other_department = Department.objects.create(
            business=cls.other_business,
            name="Other Department",
            code="OTHER-STAFF",
        )

        cls.other_business_staff_user = UserModel.objects.create_user(
            username="other_business_staff",
            email="other_business_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.other_business_employee = StaffProfile.objects.create(
            user=cls.other_business_staff_user,
            employee_id="EMP-OTHER-001",
            department=cls.other_department,
        )

        today = timezone.localdate()

        cls.leave = LeaveRequest.objects.create(
            employee=cls.employee,
            leave_type=LeaveRequest.LeaveType.CASUAL,
            start_date=today + timedelta(days=5),
            end_date=today + timedelta(days=6),
            reason="Personal work",
            status=LeaveRequest.Status.PENDING,
        )

        cls.other_business_leave = LeaveRequest.objects.create(
            employee=cls.other_business_employee,
            leave_type=LeaveRequest.LeaveType.SICK,
            start_date=today + timedelta(days=5),
            end_date=today + timedelta(days=6),
            reason="Medical appointment",
            status=LeaveRequest.Status.PENDING,
        )

    def setUp(self):

        self.client.force_login(self.admin)

        self.management_url = reverse(
            "hr:leave_management"
        )

    def review_url(self, leave):

        return (
            reverse(
                "hr:leave_review",
                kwargs={"leave_id": leave.pk},
            )
            + f"?business={self.business.pk}"
        )

    def test_admin_can_view_leave_requests_for_own_business(self):

        response = self.client.get(
            self.management_url,
            {"business": self.business.pk},
        )

        self.assertEqual(response.status_code, 200)

        leave_requests = list(
            response.context["leave_requests"]
        )

        self.assertIn(
            self.leave,
            leave_requests,
        )

        self.assertNotIn(
            self.other_business_leave,
            leave_requests,
        )

    def test_admin_can_approve_pending_leave(self):

        response = self.client.post(
            self.review_url(self.leave),
            {
                "action": "approve",
                "admin_comment": "Approved. Take care.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.leave.refresh_from_db()

        self.assertEqual(
            self.leave.status,
            LeaveRequest.Status.APPROVED,
        )

        self.assertEqual(
            self.leave.admin_comment,
            "Approved. Take care.",
        )

        self.assertEqual(
            self.leave.reviewed_by,
            self.admin,
        )

        self.assertIsNotNone(
            self.leave.reviewed_at,
        )

    def test_admin_can_reject_leave_with_reason(self):

        response = self.client.post(
            self.review_url(self.leave),
            {
                "action": "reject",
                "admin_comment": "Insufficient staffing.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.leave.refresh_from_db()

        self.assertEqual(
            self.leave.status,
            LeaveRequest.Status.REJECTED,
        )

        self.assertEqual(
            self.leave.admin_comment,
            "Insufficient staffing.",
        )

        self.assertEqual(
            self.leave.reviewed_by,
            self.admin,
        )

        self.assertIsNotNone(
            self.leave.reviewed_at,
        )

    def test_admin_cannot_reject_leave_without_reason(self):

        response = self.client.post(
            self.review_url(self.leave),
            {
                "action": "reject",
                "admin_comment": "",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.leave.refresh_from_db()

        self.assertEqual(
            self.leave.status,
            LeaveRequest.Status.PENDING,
        )

        self.assertIsNone(
            self.leave.reviewed_by,
        )

        self.assertIsNone(
            self.leave.reviewed_at,
        )

    def test_admin_cannot_review_leave_from_another_business(self):

        response = self.client.post(
            self.review_url(self.other_business_leave),
            {
                "action": "approve",
                "admin_comment": "Approved",
            },
        )

        self.assertEqual(response.status_code, 404)

        self.other_business_leave.refresh_from_db()

        self.assertEqual(
            self.other_business_leave.status,
            LeaveRequest.Status.PENDING,
        )

    def test_already_reviewed_leave_cannot_be_reviewed_again(self):

        self.leave.status = LeaveRequest.Status.APPROVED
        self.leave.admin_comment = "Already approved."
        self.leave.reviewed_by = self.admin
        self.leave.reviewed_at = timezone.now()
        self.leave.save()

        original_comment = self.leave.admin_comment
        original_reviewed_at = self.leave.reviewed_at

        response = self.client.post(
            self.review_url(self.leave),
            {
                "action": "reject",
                "admin_comment": "Try to reject again.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.leave.refresh_from_db()

        self.assertEqual(
            self.leave.status,
            LeaveRequest.Status.APPROVED,
        )

        self.assertEqual(
            self.leave.admin_comment,
            original_comment,
        )

        self.assertEqual(
            self.leave.reviewed_at,
            original_reviewed_at,
        )

    def test_get_request_cannot_review_leave(self):

        response = self.client.get(
            self.review_url(self.leave),
        )

        self.assertEqual(response.status_code, 405)

        self.leave.refresh_from_db()

        self.assertEqual(
            self.leave.status,
            LeaveRequest.Status.PENDING,
        )

    def test_staff_cannot_access_admin_leave_management(self):

        self.client.force_login(self.staff_user)

        response = self.client.get(
            self.management_url,
        )

        self.assertEqual(response.status_code, 403)

    def test_customer_cannot_access_admin_leave_management(self):

        self.client.force_login(self.customer)

        response = self.client.get(
            self.management_url,
        )

        self.assertEqual(response.status_code, 403)



class AttendanceManagementAndCorrectionTests(StaffTestDataMixin, TestCase):
    def setUp(self):
        self.other_business = Business.objects.create(
            name="Other Attendance Test Clinic"
        )

        self.other_department = Department.objects.create(
            business=self.other_business,
            name="Other General Medicine",
            code="OTHER-STAFF-GEN",
        )

        self.other_business_staff_user = UserModel.objects.create_user(
            username="other_business_staff",
            email="other_business_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        self.other_business_employee = StaffProfile.objects.create(
            user=self.other_business_staff_user,
            employee_id="EMP-OTHER-001",
            department=self.other_department,
            designation="Receptionist",
        )

        self.owner = UserModel.objects.create_user(
            username="attendance_test_owner",
            email="attendance_test_owner@test.com",
            password="TestPassword123!",
            role=User.Role.OWNER,
        )

        BusinessMembership.objects.create(
            business=self.business,
            user=self.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

        self.attendance_date = timezone.localdate() - timedelta(days=1)

    def datetime_input(self, attendance_date, hour, minute=0):
        value = timezone.make_aware(
            datetime.combine(attendance_date, time(hour, minute))
        )
        return timezone.localtime(value).strftime("%Y-%m-%dT%H:%M")

    def valid_attendance_data(self, employee=None):
        return {
            "business_id": str(self.business.pk),
            "employee": str((employee or self.employee).pk),
            "date": self.attendance_date.isoformat(),
            "check_in": self.datetime_input(self.attendance_date, 9),
            "check_out": self.datetime_input(self.attendance_date, 17),
        }

    def test_admin_can_view_attendance_management(self):
        own_record = Attendance.objects.create(
            employee=self.employee,
            date=self.attendance_date,
            check_in=timezone.make_aware(
                datetime.combine(self.attendance_date, time(9))
            ),
        )

        Attendance.objects.create(
            employee=self.other_business_employee,
            date=self.attendance_date,
            check_in=timezone.make_aware(
                datetime.combine(self.attendance_date, time(9))
            ),
        )

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("staff:attendance_management"),
            {
                "business": self.business.pk,
                "date": self.attendance_date.isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)

        records = list(response.context["attendance_records"])

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].pk, own_record.pk)

    def test_owner_can_view_attendance_management(self):
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse("staff:attendance_management"),
            {"business": self.business.pk},
        )

        self.assertEqual(response.status_code, 200)

    def test_admin_cannot_edit_another_business_attendance(self):
        other_record = Attendance.objects.create(
            employee=self.other_business_employee,
            date=self.attendance_date,
            check_in=timezone.make_aware(
                datetime.combine(self.attendance_date, time(9))
            ),
        )

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse(
                "staff:attendance_correction_edit",
                args=[other_record.pk],
            ),
            {"business": self.business.pk},
        )

        self.assertEqual(response.status_code, 404)

    def test_correction_form_only_shows_employees_from_selected_business(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("staff:attendance_correction"),
            {"business": self.business.pk},
        )

        self.assertEqual(response.status_code, 200)

        employee_queryset = response.context["form"].fields["employee"].queryset

        employee_ids = list(
            employee_queryset.values_list("pk", flat=True)
        )

        self.assertIn(self.employee.pk, employee_ids)
        self.assertIn(self.other_employee.pk, employee_ids)
        self.assertNotIn(self.other_business_employee.pk, employee_ids)

    def test_admin_can_create_attendance_record(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("staff:attendance_correction"),
            self.valid_attendance_data(),
        )

        self.assertEqual(response.status_code, 302)

        record = Attendance.objects.get(
            employee=self.employee,
            date=self.attendance_date,
        )

        self.assertEqual(record.employee, self.employee)
        self.assertEqual(record.date, self.attendance_date)
        self.assertIsNotNone(record.check_in)
        self.assertIsNotNone(record.check_out)

    def test_admin_cannot_create_attendance_for_another_business_employee(self):
        self.client.force_login(self.admin)

        data = self.valid_attendance_data(
            employee=self.other_business_employee
        )

        response = self.client.post(
            reverse("staff:attendance_correction"),
            data,
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            Attendance.objects.filter(
                employee=self.other_business_employee,
                date=self.attendance_date,
            ).exists()
        )

    def test_admin_can_edit_existing_attendance(self):
        record = Attendance.objects.create(
            employee=self.employee,
            date=self.attendance_date,
            check_in=timezone.make_aware(
                datetime.combine(self.attendance_date, time(9))
            ),
        )

        self.client.force_login(self.admin)

        data = self.valid_attendance_data()
        data["check_in"] = self.datetime_input(
            self.attendance_date, 10
        )

        response = self.client.post(
            reverse(
                "staff:attendance_correction_edit",
                args=[record.pk],
            ),
            data,
        )

        self.assertEqual(response.status_code, 302)

        record.refresh_from_db()

        self.assertEqual(
            timezone.localtime(record.check_in).hour,
            10,
        )
        self.assertIsNotNone(record.check_out)

    def test_future_attendance_date_is_rejected(self):
        self.client.force_login(self.admin)

        future_date = timezone.localdate() + timedelta(days=1)
        data = self.valid_attendance_data()
        data["date"] = future_date.isoformat()
        data["check_in"] = self.datetime_input(future_date, 9)
        data["check_out"] = self.datetime_input(future_date, 17)

        response = self.client.post(
            reverse("staff:attendance_correction"),
            data,
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            Attendance.objects.filter(
                employee=self.employee,
                date=future_date,
            ).exists()
        )

    def test_check_in_date_must_match_attendance_date(self):
        self.client.force_login(self.admin)

        wrong_date = self.attendance_date - timedelta(days=1)
        data = self.valid_attendance_data()
        data["check_in"] = self.datetime_input(wrong_date, 9)

        response = self.client.post(
            reverse("staff:attendance_correction"),
            data,
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            Attendance.objects.filter(
                employee=self.employee,
                date=self.attendance_date,
            ).exists()
        )

    def test_check_out_before_check_in_is_rejected(self):
        self.client.force_login(self.admin)

        data = self.valid_attendance_data()
        data["check_in"] = self.datetime_input(
            self.attendance_date, 17
        )
        data["check_out"] = self.datetime_input(
            self.attendance_date, 9
        )

        response = self.client.post(
            reverse("staff:attendance_correction"),
            data,
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            Attendance.objects.filter(
                employee=self.employee,
                date=self.attendance_date,
            ).exists()
        )

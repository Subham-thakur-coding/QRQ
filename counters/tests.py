from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Business, BusinessMembership
from counters.models import Counter
from departments.models import Department
from staff.models import StaffProfile


User = get_user_model()


class CounterManagementPermissionTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.business = Business.objects.create(
            name="Counter Test Clinic",
        )

        cls.other_business = Business.objects.create(
            name="Other Counter Test Clinic",
        )

        cls.department = Department.objects.create(
            business=cls.business,
            name="General Medicine",
            code="GEN",
        )

        cls.other_department = Department.objects.create(
            business=cls.other_business,
            name="Other Department",
            code="OTH",
        )

        cls.hr_user = User.objects.create_user(
            username="counter_test_hr",
            email="counter_hr@test.com",
            password="TestPassword123!",
            role=User.Role.HR,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.hr_user,
            role=BusinessMembership.Role.HR,
            is_active=True,
        )

        cls.admin = User.objects.create_user(
            username="counter_test_admin",
            email="counter_admin@test.com",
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
            username="counter_test_owner",
            email="counter_owner@test.com",
            password="TestPassword123!",
            role=User.Role.OWNER,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

        cls.staff_user = User.objects.create_user(
            username="counter_test_staff",
            email="counter_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.staff_profile = StaffProfile.objects.create(
            user=cls.staff_user,
            employee_id="CTR-STAFF-001",
            department=cls.department,
            designation="Receptionist",
            is_active_employee=True,
        )

        cls.other_staff_user = User.objects.create_user(
            username="counter_other_staff",
            email="counter_other_staff@test.com",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        cls.other_staff_profile = StaffProfile.objects.create(
            user=cls.other_staff_user,
            employee_id="CTR-STAFF-002",
            department=cls.other_department,
            designation="Receptionist",
            is_active_employee=True,
        )

        cls.counter = Counter.objects.create(
            department=cls.department,
            name="Reception Counter",
            code="REC-01",
        )

        cls.counter.assigned_staff.add(cls.staff_user)

        cls.other_counter = Counter.objects.create(
            department=cls.other_department,
            name="Other Reception Counter",
            code="REC-01",
        )

    def counter_list_url(self, business=None):
        business = business or self.business

        return (
            f"{reverse('counters:counter_list')}"
            f"?business={business.pk}"
        )

    def counter_create_url(self, business=None):
        business = business or self.business

        return (
            f"{reverse('counters:counter_create')}"
            f"?business={business.pk}"
        )

    def counter_edit_url(self, counter=None, business=None):
        counter = counter or self.counter
        business = business or self.business

        return (
            f"{reverse('counters:counter_edit', args=[counter.pk])}"
            f"?business={business.pk}"
        )

    def counter_toggle_url(self, counter=None, business=None):
        counter = counter or self.counter
        business = business or self.business

        return (
            f"{reverse('counters:counter_toggle_status', args=[counter.pk])}"
            f"?business={business.pk}"
        )

    # -----------------------------------------------------
    # VIEW PERMISSIONS
    # -----------------------------------------------------

    def test_hr_can_view_counter_list(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(self.counter_list_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reception Counter")
        self.assertFalse(response.context["can_manage"])

    def test_admin_can_view_counter_list(self):

        self.client.force_login(self.admin)

        response = self.client.get(self.counter_list_url())

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage"])

    def test_owner_can_view_counter_list(self):

        self.client.force_login(self.owner)

        response = self.client.get(self.counter_list_url())

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage"])

    # -----------------------------------------------------
    # HR RESTRICTIONS
    # -----------------------------------------------------

    def test_hr_cannot_create_counter(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(self.counter_create_url())

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_edit_counter(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(self.counter_edit_url())

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_toggle_counter_status(self):

        self.client.force_login(self.hr_user)

        response = self.client.post(self.counter_toggle_url())

        self.assertEqual(response.status_code, 403)
        self.counter.refresh_from_db()
        self.assertTrue(self.counter.is_active)

    # -----------------------------------------------------
    # ADMIN AND OWNER MANAGEMENT
    # -----------------------------------------------------

    def test_admin_can_create_counter(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_create_url(),
            {
                "department": self.department.pk,
                "name": "New Admin Counter",
                "code": "ADM-01",
                "assigned_staff": [self.staff_user.pk],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 302)

        counter = Counter.objects.get(code="ADM-01")

        self.assertEqual(counter.department, self.department)
        self.assertIn(
            self.staff_user,
            counter.assigned_staff.all(),
        )

    def test_owner_can_create_counter(self):

        self.client.force_login(self.owner)

        response = self.client.post(
            self.counter_create_url(),
            {
                "department": self.department.pk,
                "name": "New Owner Counter",
                "code": "OWN-01",
                "assigned_staff": [self.staff_user.pk],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Counter.objects.filter(code="OWN-01").exists()
        )

    def test_admin_can_edit_counter(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_edit_url(),
            {
                "department": self.department.pk,
                "name": "Updated Reception",
                "code": "REC-01",
                "assigned_staff": [self.staff_user.pk],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.counter.refresh_from_db()

        self.assertEqual(
            self.counter.name,
            "Updated Reception",
        )

    def test_owner_can_edit_counter(self):

        self.client.force_login(self.owner)

        response = self.client.post(
            self.counter_edit_url(),
            {
                "department": self.department.pk,
                "name": "Owner Updated Counter",
                "code": "REC-01",
                "assigned_staff": [self.staff_user.pk],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.counter.refresh_from_db()

        self.assertEqual(
            self.counter.name,
            "Owner Updated Counter",
        )

    # -----------------------------------------------------
    # COUNTER STATUS
    # -----------------------------------------------------

    def test_admin_can_deactivate_counter(self):

        self.client.force_login(self.admin)

        response = self.client.post(self.counter_toggle_url())

        self.assertEqual(response.status_code, 302)

        self.counter.refresh_from_db()

        self.assertFalse(self.counter.is_active)

    def test_owner_can_deactivate_counter(self):

        self.client.force_login(self.owner)

        response = self.client.post(self.counter_toggle_url())

        self.assertEqual(response.status_code, 302)

        self.counter.refresh_from_db()

        self.assertFalse(self.counter.is_active)

    def test_admin_can_activate_counter(self):

        self.counter.is_active = False
        self.counter.save(update_fields=["is_active"])

        self.client.force_login(self.admin)

        response = self.client.post(self.counter_toggle_url())

        self.assertEqual(response.status_code, 302)

        self.counter.refresh_from_db()

        self.assertTrue(self.counter.is_active)

    def test_get_cannot_toggle_counter_status(self):

        self.client.force_login(self.admin)

        response = self.client.get(self.counter_toggle_url())

        self.assertEqual(response.status_code, 405)

        self.counter.refresh_from_db()

        self.assertTrue(self.counter.is_active)

    # -----------------------------------------------------
    # BUSINESS ISOLATION
    # -----------------------------------------------------

    def test_user_cannot_view_another_business_counter(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.counter_list_url(self.other_business)
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotContains(
            response,
            "Other Reception Counter",
        )

    def test_user_cannot_edit_another_business_counter(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.counter_edit_url(
                counter=self.other_counter,
                business=self.business,
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_user_cannot_create_counter_in_another_business(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_create_url(),
            {
                "department": self.other_department.pk,
                "name": "Unauthorized Counter",
                "code": "BAD-01",
                "assigned_staff": [],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            Counter.objects.filter(code="BAD-01").exists()
        )

    # -----------------------------------------------------
    # EMPLOYEE ASSIGNMENT VALIDATION
    # -----------------------------------------------------

    def test_counter_can_have_multiple_assigned_staff(self):

        second_staff = User.objects.create_user(
            username="counter_second_staff",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        StaffProfile.objects.create(
            user=second_staff,
            employee_id="CTR-STAFF-003",
            department=self.department,
            is_active_employee=True,
        )

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_edit_url(),
            {
                "department": self.department.pk,
                "name": self.counter.name,
                "code": self.counter.code,
                "assigned_staff": [
                    self.staff_user.pk,
                    second_staff.pk,
                ],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(
            self.counter.assigned_staff.count(),
            2,
        )

    def test_staff_from_another_business_cannot_be_assigned(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_edit_url(),
            {
                "department": self.department.pk,
                "name": self.counter.name,
                "code": self.counter.code,
                "assigned_staff": [
                    self.staff_user.pk,
                    self.other_staff_user.pk,
                ],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.counter.refresh_from_db()

        self.assertEqual(
            list(
                self.counter.assigned_staff.values_list(
                    "pk",
                    flat=True,
                )
            ),
            [self.staff_user.pk],
        )

    def test_inactive_employee_cannot_be_newly_assigned(self):

        self.staff_profile.is_active_employee = False
        self.staff_profile.save(
            update_fields=["is_active_employee"]
        )

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_create_url(),
            {
                "department": self.department.pk,
                "name": "Inactive Staff Counter",
                "code": "INA-01",
                "assigned_staff": [self.staff_user.pk],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            Counter.objects.filter(code="INA-01").exists()
        )

    def test_staff_without_profile_cannot_be_assigned(self):

        no_profile_staff = User.objects.create_user(
            username="counter_no_profile",
            password="TestPassword123!",
            role=User.Role.STAFF,
        )

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_create_url(),
            {
                "department": self.department.pk,
                "name": "No Profile Counter",
                "code": "NOP-01",
                "assigned_staff": [no_profile_staff.pk],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            Counter.objects.filter(code="NOP-01").exists()
        )

    def test_inactive_department_cannot_be_selected(self):

        self.department.is_active = False
        self.department.save(update_fields=["is_active"])

        self.client.force_login(self.admin)

        response = self.client.get(self.counter_create_url())

        self.assertEqual(response.status_code, 200)

        self.assertNotIn(
            self.department,
            response.context["form"].fields["department"].queryset,
        )

    def test_duplicate_counter_code_is_rejected(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.counter_create_url(),
            {
                "department": self.department.pk,
                "name": "Duplicate Counter",
                "code": "rec-01",
                "assigned_staff": [],
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            Counter.objects.filter(
                department=self.department,
                code__iexact="REC-01",
            ).count(),
            1,
        )

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Business, BusinessMembership
from departments.models import Department, Service


User = get_user_model()


class DepartmentManagementPermissionTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.business = Business.objects.create(
            name="Department Test Clinic",
        )

        cls.other_business = Business.objects.create(
            name="Other Department Test Clinic",
        )

        cls.department = Department.objects.create(
            business=cls.business,
            name="General Medicine",
            code="GEN",
            description="General medical services.",
        )

        cls.other_department = Department.objects.create(
            business=cls.other_business,
            name="Other Department",
            code="OTH",
        )

        cls.service = Service.objects.create(
            department=cls.department,
            name="General Consultation",
            description="Initial consultation.",
            estimated_duration=15,
            fee=200,
        )

        cls.other_service = Service.objects.create(
            department=cls.other_department,
            name="Other Consultation",
            estimated_duration=20,
            fee=300,
        )

        cls.hr_user = User.objects.create_user(
            username="department_test_hr",
            email="department_hr@test.com",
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
            username="department_test_admin",
            email="department_admin@test.com",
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
            username="department_test_owner",
            email="department_owner@test.com",
            password="TestPassword123!",
            role=User.Role.OWNER,
        )

        BusinessMembership.objects.create(
            business=cls.business,
            user=cls.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

    def department_list_url(self, business=None):
        business = business or self.business

        return (
            f"{reverse('departments:department_list')}"
            f"?business={business.pk}"
        )

    def department_create_url(self, business=None):
        business = business or self.business

        return (
            f"{reverse('departments:department_create')}"
            f"?business={business.pk}"
        )

    def department_edit_url(self, department=None, business=None):
        department = department or self.department
        business = business or self.business

        return (
            f"{reverse('departments:department_edit', args=[department.pk])}"
            f"?business={business.pk}"
        )

    def department_toggle_url(self, department=None, business=None):
        department = department or self.department
        business = business or self.business

        return (
            f"{reverse('departments:department_toggle_status', args=[department.pk])}"
            f"?business={business.pk}"
        )

    def service_create_url(self, department=None, business=None):
        department = department or self.department
        business = business or self.business

        return (
            f"{reverse('departments:service_create', args=[department.pk])}"
            f"?business={business.pk}"
        )

    def service_edit_url(self, service=None, department=None, business=None):
        service = service or self.service
        department = department or self.department
        business = business or self.business

        return (
            f"{reverse(
                'departments:service_edit',
                args=[department.pk, service.pk],
            )}?business={business.pk}"
        )

    def service_toggle_url(self, service=None, department=None, business=None):
        service = service or self.service
        department = department or self.department
        business = business or self.business

        return (
            f"{reverse(
                'departments:service_toggle_status',
                args=[department.pk, service.pk],
            )}?business={business.pk}"
        )

    def valid_department_data(self, name="New Department", code="NEW"):
        return {
            "name": name,
            "code": code,
            "description": "Department test description.",
        }

    def valid_service_data(self, name="New Service"):
        return {
            "name": name,
            "description": "Service test description.",
            "estimated_duration": 25,
            "fee": "350.00",
            "sort_order": 1,
        }

    # -----------------------------------------------------
    # DEPARTMENT LIST AND BUSINESS ISOLATION
    # -----------------------------------------------------

    def test_hr_can_view_department_list_read_only(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(
            self.department_list_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["can_manage"])

        self.assertContains(response, "General Medicine")
        self.assertNotContains(response, "Other Department")

    def test_admin_can_view_department_list(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.department_list_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage"])

    def test_owner_can_view_department_list(self):

        self.client.force_login(self.owner)

        response = self.client.get(
            self.department_list_url()
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage"])

    def test_user_cannot_select_an_unassigned_business(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.department_list_url(self.other_business)
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["business"])
        self.assertEqual(len(response.context["departments"]), 0)

    # -----------------------------------------------------
    # DEPARTMENT PERMISSIONS
    # -----------------------------------------------------

    def test_hr_cannot_create_department(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(
            self.department_create_url()
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_edit_department(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(
            self.department_edit_url()
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_toggle_department_status(self):

        self.client.force_login(self.hr_user)

        response = self.client.post(
            self.department_toggle_url()
        )

        self.assertEqual(response.status_code, 403)

        self.department.refresh_from_db()
        self.assertTrue(self.department.is_active)

    def test_admin_can_create_department(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.department_create_url(),
            self.valid_department_data(),
        )

        self.assertEqual(response.status_code, 302)

        department = Department.objects.get(
            business=self.business,
            code="NEW",
        )

        self.assertEqual(department.name, "New Department")

    def test_owner_can_create_department(self):

        self.client.force_login(self.owner)

        response = self.client.post(
            self.department_create_url(),
            self.valid_department_data(
                name="Owner Department",
                code="OWN",
            ),
        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(
            Department.objects.filter(
                business=self.business,
                code="OWN",
            ).exists()
        )

    def test_admin_can_edit_department(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.department_edit_url(),
            self.valid_department_data(
                name="Updated General Medicine",
                code="GEN",
            ),
        )

        self.assertEqual(response.status_code, 302)

        self.department.refresh_from_db()

        self.assertEqual(
            self.department.name,
            "Updated General Medicine",
        )

    def test_admin_can_toggle_department_status(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.department_toggle_url()
        )

        self.assertEqual(response.status_code, 302)

        self.department.refresh_from_db()
        self.assertFalse(self.department.is_active)

    def test_department_toggle_requires_post(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.department_toggle_url()
        )

        self.assertEqual(response.status_code, 405)

        self.department.refresh_from_db()
        self.assertTrue(self.department.is_active)

    def test_admin_cannot_edit_another_business_department(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.department_edit_url(
                department=self.other_department,
                business=self.business,
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_admin_cannot_create_department_for_another_business(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.department_create_url(self.other_business),
            self.valid_department_data(
                name="Unauthorized Department",
                code="UNAUTH",
            ),
        )

        self.assertEqual(response.status_code, 302)

        self.assertFalse(
            Department.objects.filter(
                code="UNAUTH",
            ).exists()
        )

    # -----------------------------------------------------
    # SERVICE PERMISSIONS
    # -----------------------------------------------------

    def test_hr_cannot_create_service(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(
            self.service_create_url()
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_edit_service(self):

        self.client.force_login(self.hr_user)

        response = self.client.get(
            self.service_edit_url()
        )

        self.assertEqual(response.status_code, 403)

    def test_hr_cannot_toggle_service_status(self):

        self.client.force_login(self.hr_user)

        response = self.client.post(
            self.service_toggle_url()
        )

        self.assertEqual(response.status_code, 403)

        self.service.refresh_from_db()
        self.assertTrue(self.service.is_active)

    def test_admin_can_create_service(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.service_create_url(),
            self.valid_service_data(),
        )

        self.assertEqual(response.status_code, 302)

        service = Service.objects.get(
            department=self.department,
            name="New Service",
        )

        self.assertEqual(service.fee, 350)
        self.assertEqual(service.estimated_duration, 25)

    def test_owner_can_create_service(self):

        self.client.force_login(self.owner)

        response = self.client.post(
            self.service_create_url(),
            self.valid_service_data("Owner Service"),
        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(
            Service.objects.filter(
                department=self.department,
                name="Owner Service",
            ).exists()
        )

    def test_admin_can_edit_service(self):

        self.client.force_login(self.admin)

        data = self.valid_service_data(
            name="Updated Consultation"
        )

        response = self.client.post(
            self.service_edit_url(),
            data,
        )

        self.assertEqual(response.status_code, 302)

        self.service.refresh_from_db()

        self.assertEqual(
            self.service.name,
            "Updated Consultation",
        )

    def test_admin_can_toggle_service_status(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.service_toggle_url()
        )

        self.assertEqual(response.status_code, 302)

        self.service.refresh_from_db()
        self.assertFalse(self.service.is_active)

    def test_service_toggle_requires_post(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.service_toggle_url()
        )

        self.assertEqual(response.status_code, 405)

        self.service.refresh_from_db()
        self.assertTrue(self.service.is_active)

    def test_admin_cannot_access_another_business_service(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            self.service_edit_url(
                service=self.other_service,
                department=self.other_department,
                business=self.business,
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_service_is_created_under_url_department(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            self.service_create_url(),
            {
                **self.valid_service_data("Bound Service"),
                "department": self.other_department.pk,
            },
        )

        self.assertEqual(response.status_code, 302)

        service = Service.objects.get(
            name="Bound Service"
        )

        self.assertEqual(
            service.department,
            self.department,
        )

from accounts.admin import UserAdmin
from django.test import RequestFactory
from django.core.exceptions import PermissionDenied
from django.contrib import admin

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from customers.models import CustomerProfile


User = get_user_model()


class AccountSecurityTests(TestCase):

    def setUp(self):
        self.register_url = reverse("accounts:register")
        self.login_url = reverse("accounts:login")
        self.logout_url = reverse("accounts:logout")

        self.password = "QrQ!Secure2026Pass"

        self.registration_data = {
            "username": "newcustomer",
            "email": "customer@example.com",
            "phone_number": "9876543210",
            "password1": self.password,
            "password2": self.password,
        }

    def create_user(self, username="existinguser", role="CUSTOMER"):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password=self.password,
            role=role,
        )

    def test_public_registration_creates_customer_account(self):
        response = self.client.post(
            self.register_url,
            self.registration_data,
        )

        self.assertEqual(response.status_code, 302)

        user = User.objects.get(username="newcustomer")

        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertEqual(user.email, "customer@example.com")
        self.assertTrue(
            CustomerProfile.objects.filter(user=user).exists()
        )

    def test_registration_cannot_assign_privileged_roles(self):
        privileged_roles = ("HR", "ADMIN", "OWNER")

        for role in privileged_roles:
            with self.subTest(role=role):
                data = self.registration_data.copy()
                data["username"] = f"attempt_{role.lower()}"
                data["email"] = f"attempt_{role.lower()}@example.com"
                data["role"] = role

                client = Client()
                response = client.post(self.register_url, data)

                self.assertEqual(response.status_code, 302)

                user = User.objects.get(
                    username=f"attempt_{role.lower()}"
                )

                self.assertEqual(user.role, User.Role.CUSTOMER)

    def test_registration_rejects_duplicate_email_case_insensitively(self):
        self.create_user()

        data = self.registration_data.copy()
        data["email"] = "EXISTINGUSER@example.com"

        response = self.client.post(self.register_url, data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            User.objects.filter(username="newcustomer").exists()
        )

    def test_registration_rejects_invalid_password_confirmation(self):
        data = self.registration_data.copy()
        data["password2"] = "DifferentPassword!2026"

        response = self.client.post(self.register_url, data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            User.objects.filter(username="newcustomer").exists()
        )

    def test_authenticated_user_cannot_register_another_account(self):
        user = self.create_user()
        self.client.force_login(user)

        response = self.client.get(self.register_url)

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
        )

    def test_valid_user_can_login(self):
        user = self.create_user()

        response = self.client.post(
            self.login_url,
            {
                "username": user.username,
                "password": self.password,
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]),
            str(user.pk),
        )

    def test_invalid_password_cannot_login(self):
        user = self.create_user()

        response = self.client.post(
            self.login_url,
            {
                "username": user.username,
                "password": "WrongPassword!2026",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post_request(self):
        user = self.create_user()
        self.client.force_login(user)

        response = self.client.get(self.logout_url)

        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)

    def test_user_can_logout_using_post(self):
        user = self.create_user()
        self.client.force_login(user)

        response = self.client.post(self.logout_url)

        self.assertRedirects(response, self.login_url)
        self.assertNotIn("_auth_user_id", self.client.session)


class DjangoAdminRoleSecurityTests(TestCase):

    def setUp(self):
        self.factory = RequestFactory()
        self.user_admin = UserAdmin(User, admin.site)

        self.normal_admin = User.objects.create_user(
            username="admin_panel_operator",
            email="admin_panel_operator@test.com",
            password="TestPassword123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )

        self.superuser = User.objects.create_superuser(
            username="technical_superuser",
            email="technical_superuser@test.com",
            password="TestPassword123!",
        )

    def test_non_superuser_only_sees_customer_and_staff_role_choices(self):
        request = self.factory.get("/admin/accounts/user/add/")
        request.user = self.normal_admin

        field = self.user_admin.formfield_for_choice_field(
            User._meta.get_field("role"),
            request,
        )

        available_roles = {
            value for value, label in field.choices
        }

        self.assertIn(User.Role.CUSTOMER, available_roles)
        self.assertIn(User.Role.STAFF, available_roles)
        self.assertNotIn(User.Role.HR, available_roles)
        self.assertNotIn(User.Role.ADMIN, available_roles)
        self.assertNotIn(User.Role.OWNER, available_roles)

    def test_non_superuser_cannot_save_privileged_roles(self):
        request = self.factory.post("/admin/accounts/user/add/")
        request.user = self.normal_admin

        privileged_roles = (
            User.Role.HR,
            User.Role.ADMIN,
            User.Role.OWNER,
        )

        for role in privileged_roles:
            with self.subTest(role=role):
                username = f"blocked_{role.lower()}"

                user = User(
                    username=username,
                    email=f"{username}@test.com",
                    role=role,
                )

                with self.assertRaises(PermissionDenied):
                    self.user_admin.save_model(
                        request,
                        user,
                        form=None,
                        change=False,
                    )

                self.assertFalse(
                    User.objects.filter(username=username).exists()
                )

    def test_superuser_can_save_privileged_roles(self):
        request = self.factory.post("/admin/accounts/user/add/")
        request.user = self.superuser

        privileged_roles = (
            User.Role.HR,
            User.Role.ADMIN,
            User.Role.OWNER,
        )

        for role in privileged_roles:
            with self.subTest(role=role):
                username = f"allowed_{role.lower()}"

                user = User(
                    username=username,
                    email=f"{username}@test.com",
                    role=role,
                )

                self.user_admin.save_model(
                    request,
                    user,
                    form=None,
                    change=False,
                )

                self.assertTrue(
                    User.objects.filter(
                        username=username,
                        role=role,
                    ).exists()
                )

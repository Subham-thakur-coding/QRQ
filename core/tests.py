from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Business, BusinessMembership


User = get_user_model()


class OwnerAccountProvisioningTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            username="businessowner",
            email="owner@example.com",
            password="OwnerPassword!928",
            role=User.Role.OWNER,
        )

        self.business = Business.objects.create(
            name="Owner Test Clinic",
            business_type=Business.BusinessType.CLINIC,
        )

        BusinessMembership.objects.create(
            business=self.business,
            user=self.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

        self.other_business = Business.objects.create(
            name="Another Test Clinic",
            business_type=Business.BusinessType.CLINIC,
        )

        self.url = reverse("core:owner_account_management")

        self.client.force_login(self.owner)

    def provision_data(self, username, role, business=None):
        return {
            "business": business.pk if business else self.business.pk,
            "role": role,
            "username": username,
            "email": f"{username}@example.com",
            "phone_number": "9876543210",
            "password1": "N3tVibe!SecurePass2026",
            "password2": "N3tVibe!SecurePass2026",
        }

    def test_owner_can_create_admin_account(self):
        response = self.client.post(
            self.url,
            self.provision_data("testadmin", User.Role.ADMIN),
        )

        self.assertEqual(response.status_code, 302)

        admin_user = User.objects.get(username="testadmin")

        self.assertEqual(admin_user.role, User.Role.ADMIN)
        self.assertFalse(admin_user.is_staff)
        self.assertFalse(admin_user.is_superuser)
        self.assertTrue(
            admin_user.check_password("N3tVibe!SecurePass2026")
        )

        membership = BusinessMembership.objects.get(
            user=admin_user,
            business=self.business,
        )

        self.assertEqual(
            membership.role,
            BusinessMembership.Role.ADMIN,
        )
        self.assertTrue(membership.is_active)

    def test_owner_can_create_hr_account(self):
        response = self.client.post(
            self.url,
            self.provision_data("testhr", User.Role.HR),
        )

        self.assertEqual(response.status_code, 302)

        hr_user = User.objects.get(username="testhr")

        self.assertEqual(hr_user.role, User.Role.HR)

        self.assertTrue(
            BusinessMembership.objects.filter(
                user=hr_user,
                business=self.business,
                role=BusinessMembership.Role.HR,
                is_active=True,
            ).exists()
        )

    def test_owner_cannot_assign_account_to_unowned_business(self):
        response = self.client.post(
            self.url,
            self.provision_data(
                "unauthorizedadmin",
                User.Role.ADMIN,
                business=self.other_business,
            ),
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            User.objects.filter(
                username="unauthorizedadmin"
            ).exists()
        )

        self.assertFalse(
            BusinessMembership.objects.filter(
                business=self.other_business,
                user__username="unauthorizedadmin",
            ).exists()
        )

    def test_owner_cannot_create_staff_or_customer_account(self):
        for role in (User.Role.STAFF, User.Role.CUSTOMER, User.Role.OWNER):
            with self.subTest(role=role):
                username = f"invalid_{role.lower()}"

                response = self.client.post(
                    self.url,
                    self.provision_data(username, role),
                )

                self.assertEqual(response.status_code, 200)
                self.assertFalse(
                    User.objects.filter(username=username).exists()
                )

    def test_owner_without_business_cannot_open_management_page(self):
        owner_without_business = User.objects.create_user(
            username="ownerwithoutbusiness",
            email="owner2@example.com",
            password="OwnerPassword!928",
            role=User.Role.OWNER,
        )

        self.client.force_login(owner_without_business)

        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
            fetch_redirect_response=False,
        )

    def test_non_owner_cannot_access_provisioning_page(self):
        admin_user = User.objects.create_user(
            username="regularadmin",
            email="admin@example.com",
            password="AdminPassword!928",
            role=User.Role.ADMIN,
        )

        self.client.force_login(admin_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_account_list_contains_only_selected_business_accounts(self):
        other_admin = User.objects.create_user(
            username="otherbusinessadmin",
            email="otheradmin@example.com",
            password="AdminPassword!928",
            role=User.Role.ADMIN,
        )

        BusinessMembership.objects.create(
            business=self.other_business,
            user=other_admin,
            role=BusinessMembership.Role.ADMIN,
        )

        response = self.client.get(
            self.url,
            {"business": self.business.pk},
        )

        self.assertEqual(response.status_code, 200)

        listed_accounts = list(response.context["accounts"])

        self.assertEqual(listed_accounts, [])
        self.assertNotIn(
            other_admin,
            [membership.user for membership in listed_accounts],
        )


# =========================================================
# BUSINESS PROFILE MANAGEMENT TESTS
# =========================================================

class BusinessProfileManagementTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            username="profileowner",
            email="profileowner@example.com",
            password="OwnerPassword!928",
            role=User.Role.OWNER,
        )

        self.business = Business.objects.create(
            name="Profile Test Clinic",
            business_type=Business.BusinessType.CLINIC,
        )

        BusinessMembership.objects.create(
            business=self.business,
            user=self.owner,
            role=BusinessMembership.Role.OWNER,
            is_active=True,
        )

        self.other_business = Business.objects.create(
            name="Unauthorized Clinic",
            business_type=Business.BusinessType.CLINIC,
        )

        self.url = reverse("core:business_profile")
        self.client.force_login(self.owner)

    def profile_data(self, business=None, name="Updated Clinic"):
        selected_business = business or self.business

        return {
            "business_id": selected_business.pk,
            "name": name,
            "business_type": Business.BusinessType.CLINIC,
            "phone": "9876543210",
            "email": "updated@example.com",
            "address": "Updated Test Address",
            "upi_id": "updated@upi",
            "upi_payee_name": "Updated Payee",
            "currency": "inr",
            "timezone": "Asia/Kolkata",
        }

    def create_member(self, username, role, business=None):
        user = User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password="TestPassword!928",
            role=role,
        )

        BusinessMembership.objects.create(
            business=business or self.business,
            user=user,
            role=role,
            is_active=True,
        )

        return user

    def test_owner_can_view_and_update_business_profile(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["can_manage"])

        response = self.client.post(
            self.url,
            self.profile_data(name="Owner Updated Clinic"),
        )

        self.assertEqual(response.status_code, 302)

        self.business.refresh_from_db()
        self.assertEqual(self.business.name, "Owner Updated Clinic")
        self.assertEqual(self.business.email, "updated@example.com")
        self.assertEqual(self.business.currency, "INR")

    def test_admin_can_update_business_profile(self):
        admin = self.create_member("profileadmin", User.Role.ADMIN)
        self.client.force_login(admin)

        response = self.client.post(
            self.url,
            self.profile_data(name="Admin Updated Clinic"),
        )

        self.assertEqual(response.status_code, 302)

        self.business.refresh_from_db()
        self.assertEqual(self.business.name, "Admin Updated Clinic")

    def test_hr_can_view_business_profile_as_read_only(self):
        hr = self.create_member("profilehr", User.Role.HR)
        self.client.force_login(hr)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["can_manage"])

        for field in response.context["form"].fields.values():
            self.assertTrue(field.disabled)

    def test_hr_cannot_update_business_profile_with_direct_post(self):
        hr = self.create_member("profilehrpost", User.Role.HR)
        self.client.force_login(hr)

        response = self.client.post(
            self.url,
            self.profile_data(name="HR Unauthorized Change"),
        )

        self.assertEqual(response.status_code, 302)

        self.business.refresh_from_db()
        self.assertEqual(self.business.name, "Profile Test Clinic")

    def test_staff_and_customer_cannot_access_business_profile(self):
        for role in (User.Role.STAFF, User.Role.CUSTOMER):
            with self.subTest(role=role):
                user = User.objects.create_user(
                    username=f"profile_{role.lower()}",
                    email=f"profile_{role.lower()}@example.com",
                    password="TestPassword!928",
                    role=role,
                )

                self.client.force_login(user)
                response = self.client.get(self.url)

                self.assertEqual(response.status_code, 403)

    def test_user_without_business_membership_is_denied(self):
        owner_without_business = User.objects.create_user(
            username="profileownerwithoutbusiness",
            email="profileownerwithoutbusiness@example.com",
            password="OwnerPassword!928",
            role=User.Role.OWNER,
        )

        self.client.force_login(owner_without_business)
        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
            fetch_redirect_response=False,
        )

    def test_owner_cannot_view_unassigned_business(self):
        response = self.client.get(
            self.url,
            {"business": self.other_business.pk},
        )

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
            fetch_redirect_response=False,
        )

    def test_owner_cannot_update_unassigned_business_by_post(self):
        response = self.client.post(
            self.url,
            self.profile_data(
                business=self.other_business,
                name="Unauthorized Update",
            ),
        )

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
            fetch_redirect_response=False,
        )

        self.other_business.refresh_from_db()
        self.assertEqual(
            self.other_business.name,
            "Unauthorized Clinic",
        )

    def test_invalid_business_selection_redirects_safely(self):
        response = self.client.get(
            self.url,
            {"business": "not-a-number"},
        )

        self.assertRedirects(
            response,
            self.url,
            fetch_redirect_response=False,
        )

    def test_inactive_membership_cannot_access_business_profile(self):
        membership = BusinessMembership.objects.get(
            user=self.owner,
            business=self.business,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])

        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
            fetch_redirect_response=False,
        )

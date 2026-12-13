from django.core import mail
from django.test import TestCase
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from core.factories import PASSWORD, make_user

from .models import User


class RegistrationLoginTests(TestCase):
    def test_register_creates_customer_logs_in_and_sends_email(self):
        response = self.client.post(reverse("accounts:register"), {
            "first_name": "Asha", "last_name": "K", "email": "Asha@Example.com", "phone": "9876543210",
            "role": "customer", "password1": PASSWORD, "password2": PASSWORD,
        })
        self.assertRedirects(response, reverse("dashboard:panel"), fetch_redirect_response=False)
        user = User.objects.get(email="asha@example.com")
        self.assertEqual(user.role, "customer")
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.password.startswith("pbkdf2_"))  # hashed, never plain text
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(len(mail.outbox), 1)

    def test_cannot_register_as_admin(self):
        response = self.client.post(reverse("accounts:register"), {
            "first_name": "Evil", "email": "evil@example.com", "role": "admin",
            "password1": PASSWORD, "password2": PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="evil@example.com").exists())

    def test_duplicate_email_rejected(self):
        make_user("dup@example.com")
        response = self.client.post(reverse("accounts:register"), {
            "first_name": "Dup", "email": "DUP@example.com", "role": "customer",
            "password1": PASSWORD, "password2": PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(email__iexact="dup@example.com").count(), 1)

    def test_password_mismatch_rejected(self):
        response = self.client.post(reverse("accounts:register"), {
            "first_name": "A", "email": "a@example.com", "role": "customer",
            "password1": PASSWORD, "password2": "Different123!",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="a@example.com").exists())

    def test_login_and_logout(self):
        make_user("login@example.com")
        response = self.client.post(reverse("accounts:login"), {"username": "login@example.com",
                                                                 "password": PASSWORD})
        self.assertRedirects(response, reverse("dashboard:panel"), fetch_redirect_response=False)
        self.assertIn("_auth_user_id", self.client.session)
        response = self.client.post(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_password_rejected(self):
        make_user("login@example.com")
        response = self.client.post(reverse("accounts:login"), {"username": "login@example.com", "password": "bad"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_password_reset_sends_email(self):
        make_user("reset@example.com")
        self.client.post(reverse("accounts:password_reset"), {"email": "reset@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/reset/", mail.outbox[0].body)


class RolePermissionTests(TestCase):
    def setUp(self):
        self.customer = make_user("c@example.com", "customer")
        self.owner = make_user("o@example.com", "owner")
        self.admin = make_user("a@example.com", "admin")

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse("food:manage"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_customer_cannot_open_owner_or_admin_pages(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("food:manage")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:restaurant")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:admin")).status_code, 403)

    def test_owner_cannot_open_admin_or_customer_pages(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("dashboard:admin")).status_code, 403)
        self.assertEqual(self.client.get(reverse("cart:view")).status_code, 403)

    def test_admin_can_open_admin_dashboard(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:admin")).status_code, 200)

    def test_panel_redirects_by_role(self):
        for user, target in ((self.customer, "dashboard:customer"), (self.owner, "dashboard:restaurant"),
                             (self.admin, "dashboard:admin")):
            self.client.force_login(user)
            self.assertRedirects(self.client.get(reverse("dashboard:panel")), reverse(target),
                                 fetch_redirect_response=False)

    def test_superuser_gets_admin_role(self):
        su = User.objects.create_superuser(email="root@example.com", password=PASSWORD)
        self.assertEqual(su.role, "admin")


class AuthAPITests(APITestCase):
    def test_register_returns_token(self):
        response = self.client.post(reverse("api-register"), {
            "email": "api@example.com", "password": PASSWORD, "first_name": "Api"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertIn("token", response.data)
        self.assertEqual(response.data["user"]["role"], "customer")

    def test_register_validation_errors(self):
        make_user("taken@example.com")
        response = self.client.post(reverse("api-register"), {"email": "taken@example.com", "password": PASSWORD},
                                    format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.post(reverse("api-register"), {"email": "x@example.com", "password": "123"},
                                    format="json")
        self.assertEqual(response.status_code, 400)

    def test_register_cannot_choose_admin_role(self):
        response = self.client.post(reverse("api-register"), {
            "email": "adm@example.com", "password": PASSWORD, "role": "admin"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_login_logout(self):
        make_user("api@example.com")
        response = self.client.post(reverse("api-login"), {"email": "api@example.com", "password": PASSWORD},
                                    format="json")
        self.assertEqual(response.status_code, 200)
        token = response.data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        response = self.client.post(reverse("api-logout"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Token.objects.filter(key=token).exists())

    def test_login_wrong_password(self):
        make_user("api@example.com")
        response = self.client.post(reverse("api-login"), {"email": "api@example.com", "password": "nope"},
                                    format="json")
        self.assertEqual(response.status_code, 401)

    def test_logout_requires_authentication(self):
        self.assertIn(self.client.post(reverse("api-logout")).status_code, (401, 403))

    def test_password_reset_api_never_reveals_accounts(self):
        make_user("known@example.com")
        known = self.client.post(reverse("api-password-reset"), {"email": "known@example.com"}, format="json")
        unknown = self.client.post(reverse("api-password-reset"), {"email": "nobody@example.com"}, format="json")
        self.assertEqual(known.status_code, 200)
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(len(mail.outbox), 1)

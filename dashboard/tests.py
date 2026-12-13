from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from cart.services import add_to_cart
from food.models import FoodItem
from orders.services import change_status, place_order
from restaurants.models import Restaurant


class SeedCommandTests(TestCase):
    def test_seed_is_idempotent(self):
        call_command("seed_data", stdout=StringIO())
        counts = (User.objects.count(), Restaurant.objects.count(), FoodItem.objects.count())
        call_command("seed_data", stdout=StringIO())
        self.assertEqual(counts, (User.objects.count(), Restaurant.objects.count(), FoodItem.objects.count()))
        self.assertEqual(User.objects.get(email="admin@foodmeal.com").role, "admin")
        self.assertTrue(User.objects.get(email="admin@foodmeal.com").is_superuser)


class PageSmokeTests(TestCase):
    """Every page renders (HTTP 200) for the right role - catches template and URL-name mistakes."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_data", stdout=StringIO())

    def assert_pages(self, names, **params):
        for name in names:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200, f"{name} returned {response.status_code}")

    def test_public_pages(self):
        self.assert_pages(["dashboard:home", "dashboard:about", "dashboard:contact", "restaurants:list",
                           "food:list", "accounts:login", "accounts:register", "accounts:password_reset",
                           "accounts:password_reset_done", "accounts:password_reset_complete"])
        restaurant = Restaurant.objects.get(name="Burger Barn")
        self.assertEqual(self.client.get(reverse("restaurants:detail", args=[restaurant.slug])).status_code, 200)
        self.assertEqual(self.client.get(reverse("restaurants:detail", args=[restaurant.slug]),
                                         {"category": "burger", "q": "fish"}).status_code, 200)
        food = FoodItem.objects.get(name="Fish Burger")
        self.assertEqual(self.client.get(reverse("food:detail", args=[food.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("dashboard:home")), "Burger Barn")

    def test_contact_form_sends_email(self):
        from django.core import mail
        response = self.client.post(reverse("dashboard:contact"), {
            "name": "Sam", "email": "sam@example.com", "subject": "Hello", "message": "Great site"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)

    def test_customer_pages_and_full_order_cycle(self):
        customer = User.objects.get(email="customer@foodmeal.com")
        owner = User.objects.get(email="owner1@foodmeal.com")
        food = FoodItem.objects.get(name="Fish Burger")
        self.client.force_login(customer)
        self.assert_pages(["dashboard:customer", "cart:view", "orders:history", "accounts:profile",
                           "accounts:address_add", "food:list", "restaurants:list", "dashboard:home"])
        add_to_cart(customer, food, 2)
        self.assert_pages(["cart:view", "orders:checkout"])
        order = place_order(user=customer, address=customer.addresses.first(), payment_method="cod",
                            coupon_code="WELCOME20")
        self.assertEqual(self.client.get(reverse("orders:tracking", args=[order.order_number])).status_code, 200)
        self.assert_pages(["orders:history", "dashboard:customer"])
        for status in ("confirmed", "preparing", "ready_for_pickup", "out_for_delivery", "delivered"):
            change_status(order.pk, status, owner)
        self.assertEqual(self.client.get(reverse("orders:tracking", args=[order.order_number])).status_code, 200)
        restaurant = food.restaurant
        self.assertEqual(self.client.get(reverse("restaurants:detail", args=[restaurant.slug])).status_code, 200)
        response = self.client.post(reverse("restaurants:add_review", args=[restaurant.slug]),
                                    {"rating": 5, "comment": "Great"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(restaurant.reviews.count(), 1)

        self.client.force_login(owner)
        self.assert_pages(["dashboard:restaurant", "restaurants:profile", "food:manage", "food:add",
                           "orders:manage", "inventory:manage", "dashboard:sales_report", "accounts:profile"])
        self.assertEqual(self.client.get(reverse("food:edit", args=[food.pk])).status_code, 200)
        report = self.client.get(reverse("dashboard:sales_report"), {"from": "2020-01-01", "to": "2100-01-01"})
        self.assertEqual(report.status_code, 200)
        self.assertContains(report, "Fish Burger")
        self.assertEqual(self.client.get(reverse("dashboard:sales_report"), {"from": "garbage"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("inventory:manage"), {"status": "low_stock"}).status_code, 200)

    def test_admin_pages(self):
        self.client.force_login(User.objects.get(email="admin@foodmeal.com"))
        self.assert_pages(["dashboard:admin", "dashboard:manage_customers", "dashboard:manage_restaurants",
                           "dashboard:manage_orders", "dashboard:manage_food", "dashboard:manage_inventory",
                           "dashboard:manage_payments", "accounts:profile"])
        self.assertEqual(self.client.get(reverse("dashboard:manage_customers"), {"role": "owner"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:manage_inventory"), {"status": "low_stock"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)  # Django admin works with custom user
        self.assertEqual(self.client.get(reverse("admin:accounts_user_add")).status_code, 200)


class AdminActionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_data", stdout=StringIO())

    def setUp(self):
        self.client.force_login(User.objects.get(email="admin@foodmeal.com"))

    def test_approve_reject_and_feature_restaurant(self):
        restaurant = Restaurant.objects.get(name="Tokyo Bowl")
        for action, check in (("reject", lambda r: r.status == "rejected"), ("approve", lambda r: r.status == "approved"),
                              ("feature", lambda r: r.is_featured)):
            self.client.post(reverse("dashboard:review_restaurant", args=[restaurant.pk]), {"action": action})
            restaurant.refresh_from_db()
            self.assertTrue(check(restaurant), action)

    def test_deactivate_customer_blocks_login(self):
        customer = User.objects.get(email="customer@foodmeal.com")
        self.client.post(reverse("dashboard:toggle_user", args=[customer.pk]))
        customer.refresh_from_db()
        self.assertFalse(customer.is_active)
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": "customer@foodmeal.com", "password": "Demo@12345"})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_cannot_be_deactivated_via_toggle(self):
        admin = User.objects.get(email="admin@foodmeal.com")
        self.assertEqual(self.client.post(reverse("dashboard:toggle_user", args=[admin.pk])).status_code, 404)

    def test_non_admin_cannot_use_admin_actions(self):
        restaurant = Restaurant.objects.get(name="Tokyo Bowl")
        self.client.force_login(User.objects.get(email="owner1@foodmeal.com"))
        response = self.client.post(reverse("dashboard:review_restaurant", args=[restaurant.pk]), {"action": "reject"})
        self.assertEqual(response.status_code, 403)

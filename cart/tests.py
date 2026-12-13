from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from core.factories import make_food, make_restaurant, make_user
from orders.models import Coupon

from . import services
from .services import CartError


class CartServiceTests(TestCase):
    def setUp(self):
        self.customer = make_user("c@example.com")
        self.restaurant = make_restaurant()
        self.burger = make_food(self.restaurant, name="Burger", price="100.00", stock=5)
        self.fries = make_food(self.restaurant, name="Fries", price="50.00", stock=10)

    def test_add_accumulates_quantity(self):
        services.add_to_cart(self.customer, self.burger, 1)
        services.add_to_cart(self.customer, self.burger, 2)
        self.assertEqual(services.get_cart(self.customer).items.get().quantity, 3)

    def test_cannot_exceed_stock(self):
        with self.assertRaises(CartError):
            services.add_to_cart(self.customer, self.burger, 6)
        services.add_to_cart(self.customer, self.burger, 5)
        with self.assertRaises(CartError):
            services.add_to_cart(self.customer, self.burger, 1)

    def test_out_of_stock_and_unavailable_items_rejected(self):
        empty = make_food(self.restaurant, name="Gone", stock=0)
        hidden = make_food(self.restaurant, name="Hidden", stock=5, is_available=False)
        with self.assertRaises(CartError):
            services.add_to_cart(self.customer, empty, 1)
        with self.assertRaises(CartError):
            services.add_to_cart(self.customer, hidden, 1)

    def test_single_restaurant_per_cart(self):
        other = make_food(make_restaurant(name="Other"), name="Pizza", stock=5)
        services.add_to_cart(self.customer, self.burger, 1)
        with self.assertRaises(CartError):
            services.add_to_cart(self.customer, other, 1)
        services.clear_cart(self.customer)
        services.add_to_cart(self.customer, other, 1)  # allowed after clearing

    def test_closed_or_unapproved_restaurant_rejected(self):
        closed = make_food(make_restaurant(name="Closed", is_open=False), name="Soup", stock=5)
        pending = make_food(make_restaurant(name="Pending", status="pending"), name="Stew", stock=5)
        for food in (closed, pending):
            with self.assertRaises(CartError):
                services.add_to_cart(self.customer, food, 1)

    def test_update_and_remove(self):
        services.add_to_cart(self.customer, self.burger, 1)
        services.set_quantity(self.customer, self.burger.pk, 4)
        self.assertEqual(services.get_cart(self.customer).items.get().quantity, 4)
        services.set_quantity(self.customer, self.burger.pk, 0)  # zero removes the item
        self.assertFalse(services.get_cart(self.customer).items.exists())
        with self.assertRaises(CartError):
            services.remove_item(self.customer, self.burger.pk)

    def test_summary_uses_server_prices_and_discount(self):
        discounted = make_food(self.restaurant, name="Deal", price="200.00", stock=5, discount_percent=10)
        services.add_to_cart(self.customer, self.burger, 2)    # 200
        services.add_to_cart(self.customer, discounted, 1)     # 180
        summary = services.cart_summary(self.customer)
        self.assertEqual(str(summary["subtotal"]), "380.00")
        self.assertEqual(str(summary["delivery_fee"]), "30.00")
        self.assertEqual(str(summary["total"]), "410.00")

    def test_coupon_in_summary(self):
        Coupon.objects.create(code="TEN", discount_type="percent", value=10,
                              valid_until=timezone.now() + timedelta(days=1))
        services.add_to_cart(self.customer, self.burger, 2)
        summary = services.cart_summary(self.customer, "ten")
        self.assertEqual(str(summary["discount"]), "20.00")
        self.assertEqual(str(summary["total"]), "210.00")
        self.assertIsNotNone(summary["coupon"])
        bad = services.cart_summary(self.customer, "NOPE")
        self.assertEqual(str(bad["discount"]), "0.00")
        self.assertTrue(bad["coupon_error"])


class CartWebTests(TestCase):
    def setUp(self):
        self.customer = make_user("c@example.com")
        self.restaurant = make_restaurant()
        self.burger = make_food(self.restaurant, name="Burger", price="100.00", stock=5)

    def test_add_update_remove_flow(self):
        self.client.force_login(self.customer)
        self.client.post(reverse("cart:add"), {"food_id": self.burger.pk, "quantity": 2})
        self.assertEqual(self.client.get(reverse("cart:view")).context["summary"]["count"], 2)
        self.client.post(reverse("cart:update"), {"food_id": self.burger.pk, "quantity": 3})
        self.assertEqual(self.client.get(reverse("cart:view")).context["summary"]["count"], 3)
        self.client.post(reverse("cart:remove"), {"food_id": self.burger.pk})
        self.assertEqual(self.client.get(reverse("cart:view")).context["summary"]["count"], 0)

    def test_apply_coupon_stored_in_session(self):
        Coupon.objects.create(code="SAVE5", discount_type="flat", value=5,
                              valid_until=timezone.now() + timedelta(days=1))
        self.client.force_login(self.customer)
        self.client.post(reverse("cart:add"), {"food_id": self.burger.pk, "quantity": 1})
        self.client.post(reverse("cart:apply_coupon"), {"code": "save5"})
        self.assertEqual(self.client.session["coupon_code"], "SAVE5")
        self.client.post(reverse("cart:apply_coupon"), {"code": "WRONG"})
        self.assertEqual(self.client.session["coupon_code"], "SAVE5")  # a bad code does not replace a good one

    def test_cart_requires_customer_login(self):
        self.assertEqual(self.client.get(reverse("cart:view")).status_code, 302)
        self.client.force_login(make_user("o@example.com", "owner"))
        self.assertEqual(self.client.get(reverse("cart:view")).status_code, 403)


class CartAPITests(APITestCase):
    def setUp(self):
        self.customer = make_user("c@example.com")
        self.food = make_food(make_restaurant(), name="Burger", price="100.00", stock=3)
        self.client.force_authenticate(self.customer)

    def test_cart_api_flow(self):
        response = self.client.post(reverse("api-cart-add"), {"food_item": self.food.pk, "quantity": 2}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["item_count"], 2)
        response = self.client.put(reverse("api-cart-update"), {"food_item": self.food.pk, "quantity": 3}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(str(response.data["subtotal"]), "300.00")
        self.assertEqual(self.client.get(reverse("api-cart")).data["item_count"], 3)
        response = self.client.delete(reverse("api-cart-remove"), {"food_item": self.food.pk}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["item_count"], 0)

    def test_stock_limit_returns_400(self):
        response = self.client.post(reverse("api-cart-add"), {"food_item": self.food.pk, "quantity": 9}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_owner_cannot_use_cart(self):
        self.client.force_authenticate(make_user("o@example.com", "owner"))
        self.assertEqual(self.client.get(reverse("api-cart")).status_code, 403)

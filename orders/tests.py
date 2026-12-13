from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from cart.services import add_to_cart
from core.factories import make_address, make_food, make_restaurant, make_user
from payments.models import Payment

from .models import Coupon, Order
from .services import OrderError, OrderPermissionError, change_status, place_order


class OrderBase:
    def build(self):
        self.owner = make_user("owner@example.com", "owner")
        self.customer = make_user("cust@example.com", "customer")
        self.admin = make_user("admin@example.com", "admin")
        self.restaurant = make_restaurant(self.owner, min_order_amount="50.00")
        self.food = make_food(self.restaurant, name="Burger", price="100.00", stock=10)
        self.address = make_address(self.customer)

    def order(self, quantity=2, method="cod", **kwargs):
        add_to_cart(self.customer, self.food, quantity)
        return place_order(user=self.customer, address=self.address, payment_method=method, **kwargs)


class PlaceOrderTests(OrderBase, TestCase):
    def setUp(self):
        self.build()

    def test_place_cod_order_calculates_totals_and_reduces_stock(self):
        order = self.order(2)
        self.assertEqual(order.status, "pending")
        self.assertEqual((str(order.subtotal), str(order.delivery_fee), str(order.discount), str(order.total)),
                         ("200.00", "30.00", "0.00", "230.00"))
        self.assertTrue(order.order_number.startswith("FD"))
        item = order.items.get()
        self.assertEqual((item.food_name, str(item.unit_price), item.quantity), ("Burger", "100.00", 2))
        self.assertEqual(order.status_history.count(), 1)
        self.assertEqual(Payment.objects.get(order=order).method, "cod")
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 8)
        self.assertFalse(self.customer.cart.items.exists())  # cart emptied

    def test_price_snapshot_survives_later_price_change(self):
        order = self.order(1)
        self.food.price = 999
        self.food.save()
        self.assertEqual(str(order.items.get().unit_price), "100.00")

    def test_coupon_discount_and_usage_count(self):
        coupon = Coupon.objects.create(code="SAVE10", discount_type="percent", value=10,
                                       valid_until=timezone.now() + timedelta(days=1))
        order = self.order(2, coupon_code="save10")
        self.assertEqual((str(order.discount), str(order.total)), ("20.00", "210.00"))
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)

    def test_expired_or_exhausted_coupon_rejected_and_nothing_saved(self):
        Coupon.objects.create(code="OLD", discount_type="flat", value=10, valid_from=timezone.now() - timedelta(days=5),
                              valid_until=timezone.now() - timedelta(days=1))
        add_to_cart(self.customer, self.food, 1)
        with self.assertRaises(OrderError):
            place_order(user=self.customer, address=self.address, payment_method="cod", coupon_code="OLD")
        self.assertEqual(Order.objects.count(), 0)
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 10)

    def test_insufficient_stock_blocks_order_atomically(self):
        add_to_cart(self.customer, self.food, 5)
        inventory = self.food.inventory
        inventory.quantity = 3  # someone else bought stock meanwhile
        inventory.save()
        with self.assertRaises(OrderError):
            place_order(user=self.customer, address=self.address, payment_method="cod")
        self.assertEqual(Order.objects.count(), 0)
        inventory.refresh_from_db()
        self.assertEqual(inventory.quantity, 3)
        self.assertTrue(self.customer.cart.items.exists())  # cart kept so the customer can adjust it

    def test_empty_cart_and_foreign_address_rejected(self):
        with self.assertRaises(OrderError):
            place_order(user=self.customer, address=self.address, payment_method="cod")
        add_to_cart(self.customer, self.food, 1)
        foreign = make_address(make_user("other@example.com"))
        with self.assertRaises(OrderError):
            place_order(user=self.customer, address=foreign, payment_method="cod")

    def test_minimum_order_amount_enforced(self):
        cheap = make_food(self.restaurant, name="Tiny", price="10.00", stock=5)
        add_to_cart(self.customer, cheap, 1)
        with self.assertRaises(OrderError):
            place_order(user=self.customer, address=self.address, payment_method="cod")

    def test_confirmation_email_sent_after_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.order(1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Order confirmation", mail.outbox[0].subject)


class OrderStatusTests(OrderBase, TestCase):
    def setUp(self):
        self.build()

    def test_full_lifecycle_by_owner_with_history_and_emails(self):
        order = self.order(1)
        with self.captureOnCommitCallbacks(execute=True):
            for status in ("confirmed", "preparing", "ready_for_pickup", "out_for_delivery", "delivered"):
                order = change_status(order.pk, status, self.owner)
        order.refresh_from_db()
        self.assertEqual(order.status, "delivered")
        self.assertEqual(order.payment_status, "paid")  # COD is marked paid on delivery
        self.assertEqual(order.status_history.count(), 6)
        subjects = " ".join(m.subject for m in mail.outbox)
        for text in ("Order accepted", "Order on the way", "Order delivered"):
            self.assertIn(text, subjects)

    def test_invalid_transition_rejected(self):
        order = self.order(1)
        with self.assertRaises(OrderError):
            change_status(order.pk, "delivered", self.owner)
        order = change_status(order.pk, "confirmed", self.owner)
        with self.assertRaises(OrderError):
            change_status(order.pk, "pending", self.owner)

    def test_other_owner_and_customer_cannot_change_status(self):
        order = self.order(1)
        other_owner = make_user("o2@example.com", "owner")
        make_restaurant(other_owner, name="Other")
        with self.assertRaises(OrderPermissionError):
            change_status(order.pk, "confirmed", other_owner)
        with self.assertRaises(OrderPermissionError):
            change_status(order.pk, "confirmed", self.customer)
        order.refresh_from_db()
        self.assertEqual(order.status, "pending")

    def test_customer_cancel_restores_stock_once(self):
        order = self.order(3)
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 7)
        with self.captureOnCommitCallbacks(execute=True):
            order = change_status(order.pk, "cancelled", self.customer, note="Changed my mind")
        self.assertEqual(order.status, "cancelled")
        self.assertEqual(order.cancellation_reason, "Changed my mind")
        self.assertTrue(order.stock_restored)
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 10)
        with self.assertRaises(OrderError):  # cannot cancel again -> no duplicate restoration
            change_status(order.pk, "cancelled", self.customer)
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 10)
        self.assertIn("Order cancelled", " ".join(m.subject for m in mail.outbox))

    def test_customer_cannot_cancel_after_preparing(self):
        order = self.order(1)
        order = change_status(order.pk, "confirmed", self.owner)
        order = change_status(order.pk, "preparing", self.owner)
        with self.assertRaises(OrderPermissionError):
            change_status(order.pk, "cancelled", self.customer)

    def test_owner_rejecting_order_restores_stock(self):
        order = self.order(2)
        change_status(order.pk, "cancelled", self.owner, note="Out of ingredients")
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 10)

    def test_paid_online_order_cancel_marks_refund_pending(self):
        order = self.order(1, method="razorpay")
        payment = Payment.objects.create(order=order, method="razorpay", amount=order.total,
                                         razorpay_order_id="order_x", razorpay_payment_id="pay_x", status="paid")
        order.payment_status = "paid"
        order.save()
        change_status(order.pk, "cancelled", self.customer)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "refund_pending")


class OrderWebTests(OrderBase, TestCase):
    def setUp(self):
        self.build()

    def test_checkout_cod_flow_and_tracking(self):
        self.client.force_login(self.customer)
        add_to_cart(self.customer, self.food, 2)
        response = self.client.get(reverse("orders:checkout"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("orders:checkout"), {
            "address": self.address.pk, "payment_method": "cod", "notes": "Ring the bell"})
        order = Order.objects.get()
        self.assertRedirects(response, reverse("orders:tracking", args=[order.order_number]),
                             fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("orders:tracking", args=[order.order_number])).status_code, 200)
        self.assertEqual(self.client.get(reverse("orders:history")).status_code, 200)

    def test_checkout_online_redirects_to_payment(self):
        self.client.force_login(self.customer)
        add_to_cart(self.customer, self.food, 1)
        response = self.client.post(reverse("orders:checkout"), {"address": self.address.pk,
                                                                  "payment_method": "razorpay"})
        order = Order.objects.get()
        self.assertRedirects(response, reverse("payments:pay", args=[order.order_number]),
                             fetch_redirect_response=False)

    def test_checkout_without_address_redirects_to_add_address(self):
        customer = make_user("noaddr@example.com")
        add_to_cart(customer, self.food, 1)
        self.client.force_login(customer)
        response = self.client.get(reverse("orders:checkout"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:address_add"), response["Location"])

    def test_customer_cannot_see_someone_elses_order(self):
        order = self.order(1)
        self.client.force_login(make_user("stranger@example.com"))
        self.assertEqual(self.client.get(reverse("orders:tracking", args=[order.order_number])).status_code, 404)

    def test_customer_cancel_view(self):
        order = self.order(1)
        self.client.force_login(self.customer)
        self.client.post(reverse("orders:cancel", args=[order.order_number]))
        order.refresh_from_db()
        self.assertEqual(order.status, "cancelled")

    def test_owner_manage_orders_and_update_status(self):
        order = self.order(1)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("orders:manage")), order.order_number)
        self.client.post(reverse("orders:update_status", args=[order.pk]), {"status": "confirmed"})
        order.refresh_from_db()
        self.assertEqual(order.status, "confirmed")

    def test_other_owner_cannot_update_via_web(self):
        order = self.order(1)
        other = make_user("o2@example.com", "owner")
        make_restaurant(other, name="Other")
        self.client.force_login(other)
        self.client.post(reverse("orders:update_status", args=[order.pk]), {"status": "confirmed"})
        order.refresh_from_db()
        self.assertEqual(order.status, "pending")


class OrderAPITests(OrderBase, APITestCase):
    def setUp(self):
        self.build()

    def test_create_order_api(self):
        add_to_cart(self.customer, self.food, 2)
        self.client.force_authenticate(self.customer)
        response = self.client.post(reverse("api-order-list"), {
            "address_id": self.address.pk, "payment_method": "cod", "notes": "Hi"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(str(response.data["total"]), "230.00")
        self.assertEqual(len(response.data["items"]), 1)

    def test_create_order_validation(self):
        self.client.force_authenticate(self.customer)
        response = self.client.post(reverse("api-order-list"), {"address_id": self.address.pk,
                                                                 "payment_method": "cod"}, format="json")
        self.assertEqual(response.status_code, 400)  # empty cart
        response = self.client.post(reverse("api-order-list"), {"address_id": 9999, "payment_method": "cod"},
                                    format="json")
        self.assertEqual(response.status_code, 400)

    def test_list_is_scoped_per_role(self):
        order = self.order(1)
        make_restaurant(make_user("o2@example.com", "owner"), name="Other")
        self.client.force_authenticate(self.customer)
        self.assertEqual(len(self.client.get(reverse("api-order-list")).data["results"]), 1)
        self.client.force_authenticate(self.owner)
        self.assertEqual(len(self.client.get(reverse("api-order-list")).data["results"]), 1)
        self.client.force_authenticate(make_user("stranger@example.com"))
        self.assertEqual(len(self.client.get(reverse("api-order-list")).data["results"]), 0)
        self.assertEqual(self.client.get(reverse("api-order-detail", args=[order.pk])).status_code, 404)

    def test_status_patch_permissions(self):
        order = self.order(1)
        url = reverse("api-order-status", args=[order.pk])
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.client.patch(url, {"status": "confirmed"}, format="json").status_code, 403)
        self.client.force_authenticate(self.owner)
        response = self.client.patch(url, {"status": "confirmed"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "confirmed")
        self.assertEqual(self.client.patch(url, {"status": "delivered"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"status": "bogus"}, format="json").status_code, 400)

    def test_customer_can_cancel_via_api(self):
        order = self.order(1)
        self.client.force_authenticate(self.customer)
        response = self.client.patch(reverse("api-order-status", args=[order.pk]),
                                     {"status": "cancelled", "note": "oops"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "cancelled")

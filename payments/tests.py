import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from core.factories import make_user
from orders.models import Order
from orders.tests import OrderBase

from .models import Payment
from .services import PaymentError, create_payment_order, mark_payment_failed, verify_payment, verify_signature

SECRET = "test_secret_key_123"
KEY_ID = "rzp_test_abc123"


def sign(order_id, payment_id, secret=SECRET):
    return hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def fake_client(order_id="order_TEST1"):
    client = MagicMock()
    client.order.create.return_value = {"id": order_id}
    return client


@override_settings(RAZORPAY_KEY_ID=KEY_ID, RAZORPAY_KEY_SECRET=SECRET)
class PaymentServiceTests(OrderBase, TestCase):
    def setUp(self):
        self.build()
        self.order_obj = self.order(1, method="razorpay")  # 100 + 30 delivery = 130

    def create_payment(self, order_id="order_TEST1"):
        with patch("payments.services.get_client", return_value=fake_client(order_id)) as get_client:
            return create_payment_order(self.order_obj, self.customer), get_client

    def test_create_payment_order_uses_server_amount_in_paise(self):
        payment, get_client = self.create_payment()
        self.assertEqual(payment.razorpay_order_id, "order_TEST1")
        self.assertEqual(str(payment.amount), "130.00")
        sent = get_client.return_value.order.create.call_args[0][0]
        self.assertEqual(sent["amount"], 13000)
        self.assertEqual(sent["currency"], "INR")
        self.assertEqual(sent["receipt"], self.order_obj.order_number)

    def test_existing_open_payment_is_reused(self):
        first, _ = self.create_payment()
        with patch("payments.services.get_client", return_value=fake_client("order_OTHER")) as get_client:
            second = create_payment_order(self.order_obj, self.customer)
        self.assertEqual(first.pk, second.pk)
        get_client.return_value.order.create.assert_not_called()

    def test_cannot_create_for_cod_foreign_or_cancelled_orders(self):
        with patch("payments.services.get_client", return_value=fake_client()):
            with self.assertRaises(PaymentError):
                create_payment_order(self.order_obj, make_user("stranger@example.com"))
            cod = self.order(1, method="cod")
            with self.assertRaises(PaymentError):
                create_payment_order(cod, self.customer)
            Order.objects.filter(pk=self.order_obj.pk).update(status="cancelled")
            with self.assertRaises(PaymentError):
                create_payment_order(self.order_obj, self.customer)

    @override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
    def test_missing_keys_give_clear_error(self):
        with self.assertRaises(PaymentError) as ctx:
            create_payment_order(self.order_obj, self.customer)
        self.assertIn("not configured", str(ctx.exception))

    def test_signature_helper(self):
        self.assertTrue(verify_signature("o1", "p1", sign("o1", "p1")))
        self.assertFalse(verify_signature("o1", "p1", sign("o1", "p2")))
        self.assertFalse(verify_signature("o1", "p1", ""))
        self.assertFalse(verify_signature("o1", "p1", sign("o1", "p1", secret="wrong")))

    def test_valid_signature_marks_paid_once_and_emails(self):
        payment, _ = self.create_payment()
        with self.captureOnCommitCallbacks(execute=True):
            result, ok = verify_payment(user=self.customer, razorpay_order_id="order_TEST1",
                                        razorpay_payment_id="pay_1", razorpay_signature=sign("order_TEST1", "pay_1"))
        self.assertTrue(ok)
        payment.refresh_from_db()
        self.order_obj.refresh_from_db()
        self.assertEqual((payment.status, payment.razorpay_payment_id), ("paid", "pay_1"))
        self.assertEqual(self.order_obj.payment_status, "paid")
        self.assertEqual(len(mail.outbox), 1)
        # Verifying again (browser retry / replay) is harmless and sends nothing new.
        with self.captureOnCommitCallbacks(execute=True):
            _, ok_again = verify_payment(user=self.customer, razorpay_order_id="order_TEST1",
                                         razorpay_payment_id="pay_1", razorpay_signature=sign("order_TEST1", "pay_1"))
        self.assertTrue(ok_again)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(Payment.objects.filter(status="paid").count(), 1)

    def test_invalid_signature_marks_failed_and_can_be_retried(self):
        self.create_payment()
        payment, ok = verify_payment(user=self.customer, razorpay_order_id="order_TEST1",
                                     razorpay_payment_id="pay_1", razorpay_signature="forged")
        self.assertFalse(ok)
        self.assertEqual(payment.status, "failed")
        self.order_obj.refresh_from_db()
        self.assertEqual(self.order_obj.payment_status, "failed")
        _, ok = verify_payment(user=self.customer, razorpay_order_id="order_TEST1",
                               razorpay_payment_id="pay_2", razorpay_signature=sign("order_TEST1", "pay_2"))
        self.assertTrue(ok)
        self.order_obj.refresh_from_db()
        self.assertEqual(self.order_obj.payment_status, "paid")

    def test_payment_id_cannot_be_reused_on_another_payment(self):
        self.create_payment()
        other_order = self.order(1, method="razorpay")
        Payment.objects.create(order=other_order, method="razorpay", amount=other_order.total,
                               razorpay_order_id="order_ZZZ", razorpay_payment_id="pay_dup", status="paid")
        _, ok = verify_payment(user=self.customer, razorpay_order_id="order_TEST1", razorpay_payment_id="pay_dup",
                               razorpay_signature=sign("order_TEST1", "pay_dup"))
        self.assertFalse(ok)

    def test_other_user_cannot_verify(self):
        self.create_payment()
        with self.assertRaises(PaymentError):
            verify_payment(user=make_user("stranger@example.com"), razorpay_order_id="order_TEST1",
                           razorpay_payment_id="pay_1", razorpay_signature=sign("order_TEST1", "pay_1"))

    def test_failure_event_never_downgrades_paid_payment(self):
        payment, _ = self.create_payment()
        mark_payment_failed(user=self.customer, razorpay_order_id="order_TEST1", reason="Card declined")
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.failure_reason), ("failed", "Card declined"))
        verify_payment(user=self.customer, razorpay_order_id="order_TEST1", razorpay_payment_id="pay_1",
                       razorpay_signature=sign("order_TEST1", "pay_1"))
        mark_payment_failed(user=self.customer, razorpay_order_id="order_TEST1", reason="late event")
        payment.refresh_from_db()
        self.assertEqual(payment.status, "paid")


@override_settings(RAZORPAY_KEY_ID=KEY_ID, RAZORPAY_KEY_SECRET=SECRET)
class PaymentWebTests(OrderBase, TestCase):
    def setUp(self):
        self.build()
        self.order_obj = self.order(1, method="razorpay")
        self.client.force_login(self.customer)

    def test_pay_page_exposes_only_public_key(self):
        with patch("payments.services.get_client", return_value=fake_client()):
            response = self.client.get(reverse("payments:pay", args=[self.order_obj.order_number]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, KEY_ID)
        self.assertContains(response, "order_TEST1")
        self.assertNotContains(response, SECRET)

    def test_verify_endpoint_success_and_failure(self):
        with patch("payments.services.get_client", return_value=fake_client()):
            self.client.get(reverse("payments:pay", args=[self.order_obj.order_number]))
        body = {"razorpay_order_id": "order_TEST1", "razorpay_payment_id": "pay_9", "razorpay_signature": "bad"}
        response = self.client.post(reverse("payments:verify"), json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["status"], "failed")
        body["razorpay_signature"] = sign("order_TEST1", "pay_9")
        response = self.client.post(reverse("payments:verify"), json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(self.client.get(response.json()["redirect"]).status_code, 200)

    def test_failed_event_and_failure_page(self):
        with patch("payments.services.get_client", return_value=fake_client()):
            self.client.get(reverse("payments:pay", args=[self.order_obj.order_number]))
        response = self.client.post(reverse("payments:failed"), json.dumps(
            {"razorpay_order_id": "order_TEST1", "reason": "Declined"}), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(response.json()["redirect"]).status_code, 200)
        self.assertEqual(Payment.objects.get().status, "failed")

    def test_garbage_json_is_rejected_cleanly(self):
        response = self.client.post(reverse("payments:verify"), "not json", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_gateway_error_shows_message_not_crash(self):
        broken = MagicMock()
        broken.order.create.side_effect = RuntimeError("network down")
        with patch("payments.services.get_client", return_value=broken):
            response = self.client.get(reverse("payments:pay", args=[self.order_obj.order_number]))
        self.assertRedirects(response, reverse("orders:tracking", args=[self.order_obj.order_number]),
                             fetch_redirect_response=False)


@override_settings(RAZORPAY_KEY_ID=KEY_ID, RAZORPAY_KEY_SECRET=SECRET)
class PaymentAPITests(OrderBase, APITestCase):
    def setUp(self):
        self.build()
        self.order_obj = self.order(1, method="razorpay")
        self.client.force_authenticate(self.customer)

    def test_create_and_verify(self):
        with patch("payments.services.get_client", return_value=fake_client("order_API1")):
            response = self.client.post(reverse("api-payment-create"), {"order_id": self.order_obj.pk}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["razorpay_order_id"], "order_API1")
        self.assertEqual(response.data["amount"], 13000)
        self.assertEqual(response.data["key_id"], KEY_ID)
        self.assertNotIn("secret", json.dumps(response.data).lower())
        bad = self.client.post(reverse("api-payment-verify"), {
            "razorpay_order_id": "order_API1", "razorpay_payment_id": "pay_a", "razorpay_signature": "x"}, format="json")
        self.assertEqual(bad.status_code, 400)
        good = self.client.post(reverse("api-payment-verify"), {
            "razorpay_order_id": "order_API1", "razorpay_payment_id": "pay_b",
            "razorpay_signature": sign("order_API1", "pay_b")}, format="json")
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good.data["status"], "paid")

    def test_other_customers_order_is_404_and_owner_forbidden(self):
        self.client.force_authenticate(make_user("stranger@example.com"))
        self.assertEqual(self.client.post(reverse("api-payment-create"), {"order_id": self.order_obj.pk},
                                          format="json").status_code, 404)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(reverse("api-payment-create"), {"order_id": self.order_obj.pk},
                                          format="json").status_code, 403)

    def test_anonymous_rejected(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.post(reverse("api-payment-verify"), {}, format="json").status_code, (401, 403))

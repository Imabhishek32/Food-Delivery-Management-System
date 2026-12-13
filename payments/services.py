"""Razorpay integration. Orders are created and signatures verified on the server only."""
import hashlib
import hmac
from decimal import Decimal

from django.conf import settings
from django.db import transaction

from notifications import services as notify
from orders.models import Order

from .models import Payment


class PaymentError(Exception):
    pass


def get_client():
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise PaymentError("Online payments are not configured. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env.")
    import razorpay  # imported lazily so the rest of the app works without the SDK

    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def to_paise(amount):
    return int((Decimal(amount) * 100).quantize(Decimal("1")))


def create_payment_order(order, user):
    """Create (or reuse) the Razorpay order for `order`. Returns the Payment row."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.customer_id != user.pk:
            raise PaymentError("This is not your order.")
        if order.payment_method != Order.PaymentMethod.RAZORPAY:
            raise PaymentError("This order is not an online payment order.")
        if order.payment_status == Order.PaymentStatus.PAID:
            raise PaymentError("This order has already been paid.")
        if order.status == Order.Status.CANCELLED:
            raise PaymentError("This order has been cancelled.")
        existing = order.payments.filter(method="razorpay", status=Payment.Status.CREATED,
                                         razorpay_order_id__isnull=False).first()
        if existing:
            return existing
        client = get_client()
        try:
            rp_order = client.order.create({
                "amount": to_paise(order.total), "currency": settings.CURRENCY,
                "receipt": order.order_number, "payment_capture": 1,
            })
        except Exception as exc:  # network / auth problems at Razorpay
            raise PaymentError("Could not reach the payment gateway. Please try again.") from exc
        return Payment.objects.create(order=order, method="razorpay", amount=order.total,
                                      currency=settings.CURRENCY, razorpay_order_id=rp_order["id"])


def verify_signature(razorpay_order_id, razorpay_payment_id, signature):
    """HMAC-SHA256 of 'order_id|payment_id' with the secret key, as documented by Razorpay."""
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode()
    expected = hmac.new(settings.RAZORPAY_KEY_SECRET.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


@transaction.atomic
def verify_payment(*, user, razorpay_order_id, razorpay_payment_id, razorpay_signature):
    """Returns (payment, success). Safe to call repeatedly - a paid payment is never processed twice."""
    payment = (Payment.objects.select_for_update().select_related("order")
               .filter(razorpay_order_id=razorpay_order_id).first())
    if payment is None or payment.order.customer_id != user.pk:
        raise PaymentError("Payment not found.")
    if payment.status == Payment.Status.PAID:
        return payment, True  # idempotent: already processed
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    if order.status == Order.Status.CANCELLED:
        raise PaymentError("This order has been cancelled.")

    replayed = (razorpay_payment_id and
                Payment.objects.filter(razorpay_payment_id=razorpay_payment_id).exclude(pk=payment.pk).exists())
    if replayed or not verify_signature(razorpay_order_id, razorpay_payment_id, razorpay_signature):
        payment.status = Payment.Status.FAILED
        payment.failure_reason = "Signature verification failed"
        payment.save()
        order.payment_status = Order.PaymentStatus.FAILED
        order.save(update_fields=["payment_status", "updated_at"])
        return payment, False

    payment.status = Payment.Status.PAID
    payment.razorpay_payment_id = razorpay_payment_id
    payment.razorpay_signature = razorpay_signature
    payment.failure_reason = ""
    payment.save()
    order.payment_status = Order.PaymentStatus.PAID
    order.save(update_fields=["payment_status", "updated_at"])
    transaction.on_commit(lambda: notify.send_payment_confirmation(order, payment))
    return payment, True


@transaction.atomic
def mark_payment_failed(*, user, razorpay_order_id, reason=""):
    """Called when Razorpay's checkout reports a failed attempt. Never downgrades a paid payment."""
    payment = (Payment.objects.select_for_update().select_related("order")
               .filter(razorpay_order_id=razorpay_order_id).first())
    if payment is None or payment.order.customer_id != user.pk:
        raise PaymentError("Payment not found.")
    if payment.status == Payment.Status.PAID:
        return payment
    payment.status = Payment.Status.FAILED
    payment.failure_reason = (reason or "Payment failed")[:300]
    payment.save()
    Order.objects.filter(pk=payment.order_id).exclude(payment_status=Order.PaymentStatus.PAID).update(
        payment_status=Order.PaymentStatus.FAILED)
    return payment

import json

from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.decorators import role_required
from orders.models import Order

from .services import PaymentError, create_payment_order, mark_payment_failed, verify_payment


@role_required("customer")
def pay(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    try:
        payment = create_payment_order(order, request.user)
    except PaymentError as exc:
        messages.error(request, str(exc))
        return redirect("orders:tracking", order_number=order.order_number)
    return render(request, "customer/payment.html", {
        "order": order, "payment": payment,
        "razorpay_key_id": settings.RAZORPAY_KEY_ID,   # the public key id only - never the secret
        "amount_paise": int(payment.amount * 100),
        "success_url": reverse("payments:success", args=[order.order_number]),
        "failure_url": reverse("payments:failure", args=[order.order_number]),
        "verify_url": reverse("payments:verify"),
        "failed_url": reverse("payments:failed"),
    })


def _json_body(request):
    try:
        return json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return {}


@role_required("customer")
@require_POST
def verify(request):
    data = _json_body(request)
    try:
        payment, ok = verify_payment(
            user=request.user, razorpay_order_id=data.get("razorpay_order_id", ""),
            razorpay_payment_id=data.get("razorpay_payment_id", ""),
            razorpay_signature=data.get("razorpay_signature", ""),
        )
    except PaymentError as exc:
        return JsonResponse({"status": "error", "detail": str(exc)}, status=400)
    name = payment.order.order_number
    if ok:
        return JsonResponse({"status": "success", "redirect": reverse("payments:success", args=[name])})
    return JsonResponse({"status": "failed", "redirect": reverse("payments:failure", args=[name])}, status=400)


@role_required("customer")
@require_POST
def failed(request):
    data = _json_body(request)
    try:
        payment = mark_payment_failed(user=request.user, razorpay_order_id=data.get("razorpay_order_id", ""),
                                      reason=data.get("reason", ""))
    except PaymentError as exc:
        return JsonResponse({"status": "error", "detail": str(exc)}, status=400)
    return JsonResponse({"status": "failed", "redirect": reverse("payments:failure",
                                                                  args=[payment.order.order_number])})


@role_required("customer")
def payment_success(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    return render(request, "customer/payment_success.html", {"order": order})


@role_required("customer")
def payment_failure(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    return render(request, "customer/payment_failed.html", {"order": order})

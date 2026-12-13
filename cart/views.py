from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.utils import safe_next_url
from food.models import FoodItem

from . import services
from .services import CartError

COUPON_SESSION_KEY = "coupon_code"


def _int(value, default=1):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@role_required("customer")
def cart_view(request):
    summary = services.cart_summary(request.user, request.session.get(COUPON_SESSION_KEY))
    if summary["coupon_error"]:
        request.session.pop(COUPON_SESSION_KEY, None)
        messages.warning(request, summary["coupon_error"])
    return render(request, "customer/cart.html", {"summary": summary})


@role_required("customer")
@require_POST
def add_to_cart(request):
    food = get_object_or_404(FoodItem.objects.select_related("restaurant", "inventory"), pk=_int(request.POST.get("food_id"), 0))
    try:
        services.add_to_cart(request.user, food, _int(request.POST.get("quantity"), 1))
        messages.success(request, f"Added '{food.name}' to your cart.")
    except CartError as exc:
        messages.error(request, str(exc))
    return redirect(safe_next_url(request, "cart:view"))


@role_required("customer")
@require_POST
def update_cart(request):
    try:
        services.set_quantity(request.user, _int(request.POST.get("food_id"), 0), _int(request.POST.get("quantity"), 1))
        messages.success(request, "Cart updated.")
    except CartError as exc:
        messages.error(request, str(exc))
    return redirect("cart:view")


@role_required("customer")
@require_POST
def remove_from_cart(request):
    try:
        services.remove_item(request.user, _int(request.POST.get("food_id"), 0))
        messages.success(request, "Item removed.")
    except CartError as exc:
        messages.error(request, str(exc))
    return redirect("cart:view")


@role_required("customer")
@require_POST
def clear_cart(request):
    services.clear_cart(request.user)
    request.session.pop(COUPON_SESSION_KEY, None)
    messages.success(request, "Cart cleared.")
    return redirect("cart:view")


@role_required("customer")
@require_POST
def apply_coupon(request):
    code = request.POST.get("code", "").strip().upper()
    summary = services.cart_summary(request.user, code)
    if not code:
        messages.error(request, "Enter a coupon code.")
    elif summary["coupon_error"]:
        messages.error(request, summary["coupon_error"])
    else:
        request.session[COUPON_SESSION_KEY] = code
        messages.success(request, f"Coupon {code} applied.")
    return redirect("cart:view")


@role_required("customer")
@require_POST
def remove_coupon(request):
    request.session.pop(COUPON_SESSION_KEY, None)
    messages.info(request, "Coupon removed.")
    return redirect("cart:view")

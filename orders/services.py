"""Order placement and status workflow. All money is calculated on the server."""
from decimal import Decimal

from django.db import transaction
from django.db.models import F

from cart.models import Cart
from inventory.services import InsufficientStock, reserve_stock, restore_stock
from notifications import services as notify
from payments.models import Payment
from restaurants.models import Restaurant

from .coupons import CouponError, calculate_discount, get_valid_coupon
from .models import Coupon, Order, OrderItem, OrderStatusHistory

S = Order.Status

# Allowed status transitions (restaurant owner / admin). Customers may only cancel.
ALLOWED_TRANSITIONS = {
    S.PENDING: [S.CONFIRMED, S.CANCELLED],
    S.CONFIRMED: [S.PREPARING, S.CANCELLED],
    S.PREPARING: [S.READY],
    S.READY: [S.OUT_FOR_DELIVERY],
    S.OUT_FOR_DELIVERY: [S.DELIVERED],
    S.DELIVERED: [],
    S.CANCELLED: [],
}


class OrderError(Exception):
    pass


class OrderPermissionError(OrderError):
    pass


@transaction.atomic
def place_order(*, user, address, payment_method, coupon_code="", notes=""):
    """Validate the cart, reserve stock, create the order. Everything succeeds or nothing does."""
    cart = Cart.objects.select_for_update().filter(user=user).first()
    items = list(cart.items.select_related("food_item", "food_item__restaurant")) if cart else []
    if not items:
        raise OrderError("Your cart is empty.")
    restaurant = items[0].food_item.restaurant
    if any(i.food_item.restaurant_id != restaurant.pk for i in items):
        raise OrderError("Your cart contains items from more than one restaurant.")
    if restaurant.status != Restaurant.Status.APPROVED or not restaurant.is_open:
        raise OrderError(f"{restaurant.name} is not accepting orders right now.")
    for item in items:
        if not item.food_item.is_available:
            raise OrderError(f"'{item.food_item.name}' is currently unavailable. Please remove it from your cart.")
    if address is None or address.user_id != user.pk:
        raise OrderError("Please select a valid delivery address.")
    if payment_method not in Order.PaymentMethod.values:
        raise OrderError("Please select a valid payment method.")

    # Server-side price calculation - client supplied prices are never used.
    lines = [(i.food_item, i.quantity, i.food_item.final_price) for i in items]
    subtotal = sum((price * qty for _, qty, price in lines), Decimal("0.00")).quantize(Decimal("0.01"))
    if subtotal < restaurant.min_order_amount:
        raise OrderError(f"The minimum order amount for {restaurant.name} is Rs. {restaurant.min_order_amount}.")

    coupon, discount = None, Decimal("0.00")
    if coupon_code:
        try:
            coupon = get_valid_coupon(coupon_code, subtotal, lock=True)
        except CouponError as exc:
            raise OrderError(str(exc)) from exc
        discount = calculate_discount(coupon, subtotal)
    delivery_fee = restaurant.delivery_fee
    total = max(subtotal + delivery_fee - discount, Decimal("0.00")).quantize(Decimal("0.01"))

    try:
        reserve_stock([(food, qty) for food, qty, _ in lines])
    except InsufficientStock as exc:
        raise OrderError(str(exc)) from exc

    order = Order.objects.create(
        customer=user, restaurant=restaurant, payment_method=payment_method,
        customer_name=user.get_full_name() or user.email, customer_email=user.email,
        customer_phone=address.phone, delivery_address=address.full_address, address=address,
        notes=notes[:300], subtotal=subtotal, delivery_fee=delivery_fee, discount=discount, total=total,
        coupon=coupon,
    )
    OrderItem.objects.bulk_create([
        OrderItem(order=order, food_item=food, food_name=food.name, unit_price=price, quantity=qty,
                  line_total=(price * qty).quantize(Decimal("0.01")))
        for food, qty, price in lines
    ])
    OrderStatusHistory.objects.create(order=order, status=S.PENDING, changed_by=user, note="Order placed")
    if coupon:
        Coupon.objects.filter(pk=coupon.pk).update(used_count=F("used_count") + 1)
    if payment_method == Order.PaymentMethod.COD:
        Payment.objects.create(order=order, method="cod", amount=total)

    cart.items.all().delete()
    cart.restaurant = None
    cart.save()
    transaction.on_commit(lambda: notify.send_order_confirmation(order))
    return order


def _check_permission(actor, order, new_status):
    if actor.role == "admin":
        return
    if actor.role == "owner":
        if order.restaurant.owner_id != actor.pk:
            raise OrderPermissionError("This order does not belong to your restaurant.")
        return
    if actor.role == "customer":
        if order.customer_id != actor.pk:
            raise OrderPermissionError("This is not your order.")
        if new_status != S.CANCELLED:
            raise OrderPermissionError("Customers can only cancel orders.")
        if not order.is_cancellable_by_customer:
            raise OrderPermissionError("This order can no longer be cancelled.")
        return
    raise OrderPermissionError("You are not allowed to change this order.")


@transaction.atomic
def change_status(order_id, new_status, actor, note=""):
    """Move an order to `new_status`, keeping history, stock and payment state consistent."""
    order = Order.objects.select_for_update().select_related("restaurant", "customer").get(pk=order_id)
    if new_status not in Order.Status.values:
        raise OrderError("Unknown order status.")
    _check_permission(actor, order, new_status)
    if new_status not in ALLOWED_TRANSITIONS[order.status]:
        raise OrderError(
            f"An order that is '{order.get_status_display()}' cannot be moved to "
            f"'{Order.Status(new_status).label}'.")

    order.status = new_status
    if new_status == S.CANCELLED:
        order.cancellation_reason = note[:300]
        order.payments.filter(status=Payment.Status.CREATED).update(
            status=Payment.Status.FAILED, failure_reason="Order cancelled")
        # A payment already captured needs a manual refund from the Razorpay dashboard.
        order.payments.filter(status=Payment.Status.PAID).update(status=Payment.Status.REFUND_PENDING)
        order.save()
        restore_stock(order)          # restores at most once (Order.stock_restored)
    else:
        if new_status == S.DELIVERED and order.payment_method == Order.PaymentMethod.COD:
            order.payment_status = Order.PaymentStatus.PAID
            order.payments.filter(method="cod").update(status=Payment.Status.PAID)
        order.save()
    OrderStatusHistory.objects.create(order=order, status=new_status, changed_by=actor, note=note[:300])
    transaction.on_commit(lambda: notify.send_order_status_email(order))
    return order

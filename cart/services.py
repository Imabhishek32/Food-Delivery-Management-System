from decimal import Decimal

from django.db import transaction

from orders.coupons import CouponError, calculate_discount, get_valid_coupon

from .models import Cart, CartItem

MAX_QTY_PER_ITEM = 20
TWO_PLACES = Decimal("0.01")


class CartError(ValueError):
    pass


def get_cart(user):
    return Cart.objects.get_or_create(user=user)[0]


def _validate_orderable(food):
    if not food.is_available:
        raise CartError(f"'{food.name}' is currently unavailable.")
    if not food.restaurant.is_approved or not food.restaurant.is_open:
        raise CartError(f"{food.restaurant.name} is not accepting orders right now.")


def _validate_quantity(food, quantity):
    if quantity > MAX_QTY_PER_ITEM:
        raise CartError(f"You can order at most {MAX_QTY_PER_ITEM} of one item.")
    stock = food.stock
    if stock <= 0:
        raise CartError(f"'{food.name}' is out of stock.")
    if quantity > stock:
        raise CartError(f"Only {stock} of '{food.name}' left in stock.")


@transaction.atomic
def add_to_cart(user, food, quantity=1):
    if quantity < 1:
        raise CartError("Quantity must be at least 1.")
    _validate_orderable(food)
    cart = Cart.objects.select_for_update().get_or_create(user=user)[0]
    if cart.items.exists() and cart.restaurant_id and cart.restaurant_id != food.restaurant_id:
        raise CartError("Your cart has items from another restaurant. Clear the cart to order from here.")
    item, _ = CartItem.objects.get_or_create(cart=cart, food_item=food, defaults={"quantity": 0})
    new_quantity = item.quantity + quantity
    _validate_quantity(food, new_quantity)
    item.quantity = new_quantity
    item.save()
    cart.restaurant = food.restaurant
    cart.save()
    return item


@transaction.atomic
def set_quantity(user, food_id, quantity):
    cart = get_cart(user)
    try:
        item = cart.items.select_related("food_item", "food_item__restaurant", "food_item__inventory").get(
            food_item_id=food_id)
    except CartItem.DoesNotExist:
        raise CartError("That item is not in your cart.")
    if quantity < 1:
        item.delete()
        if not cart.items.exists():
            cart.restaurant = None
            cart.save()
        return None
    _validate_quantity(item.food_item, quantity)
    item.quantity = quantity
    item.save()
    return item


@transaction.atomic
def remove_item(user, food_id):
    cart = get_cart(user)
    deleted, _ = cart.items.filter(food_item_id=food_id).delete()
    if not deleted:
        raise CartError("That item is not in your cart.")
    if not cart.items.exists():
        cart.restaurant = None
        cart.save()


@transaction.atomic
def clear_cart(user):
    cart = get_cart(user)
    cart.items.all().delete()
    cart.restaurant = None
    cart.save()


def cart_summary(user, coupon_code=None):
    """Totals are always calculated on the server from current database prices."""
    cart = get_cart(user)
    items = list(cart.items.select_related("food_item", "food_item__inventory", "food_item__restaurant"))
    lines, subtotal = [], Decimal("0.00")
    for item in items:
        unit = item.food_item.final_price
        line_total = (unit * item.quantity).quantize(TWO_PLACES)
        subtotal += line_total
        lines.append({
            "food_item": item.food_item, "food_item_id": item.food_item_id, "name": item.food_item.name,
            "quantity": item.quantity, "unit_price": unit, "line_total": line_total,
            "stock": item.food_item.stock, "available": item.food_item.is_available,
        })
    restaurant = items[0].food_item.restaurant if items else None
    delivery_fee = restaurant.delivery_fee if restaurant else Decimal("0.00")
    discount, coupon, coupon_error = Decimal("0.00"), None, None
    if coupon_code and items:
        try:
            coupon = get_valid_coupon(coupon_code, subtotal)
            discount = calculate_discount(coupon, subtotal)
        except CouponError as exc:
            coupon_error = str(exc)
    total = max(subtotal + delivery_fee - discount, Decimal("0.00")).quantize(TWO_PLACES)
    return {
        "items": lines, "restaurant": restaurant, "subtotal": subtotal.quantize(TWO_PLACES),
        "delivery_fee": delivery_fee, "discount": discount, "total": total,
        "coupon": coupon, "coupon_error": coupon_error, "count": sum(l["quantity"] for l in lines),
    }

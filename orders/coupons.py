from decimal import Decimal

from .models import Coupon

TWO_PLACES = Decimal("0.01")


class CouponError(ValueError):
    pass


def get_valid_coupon(code, subtotal, lock=False):
    """Return the coupon for `code` if it can be used on `subtotal`, else raise CouponError."""
    queryset = Coupon.objects.select_for_update() if lock else Coupon.objects
    try:
        coupon = queryset.get(code=(code or "").upper().strip())
    except Coupon.DoesNotExist:
        raise CouponError("Invalid coupon code.")
    if not coupon.is_valid_now():
        raise CouponError("This coupon has expired or is no longer available.")
    if subtotal < coupon.min_order_amount:
        raise CouponError(f"This coupon needs a minimum order of Rs. {coupon.min_order_amount}.")
    return coupon


def calculate_discount(coupon, subtotal):
    if coupon.discount_type == Coupon.DiscountType.PERCENT:
        discount = subtotal * coupon.value / Decimal("100")
        if coupon.max_discount is not None:
            discount = min(discount, coupon.max_discount)
    else:
        discount = coupon.value
    return min(discount, subtotal).quantize(TWO_PLACES)

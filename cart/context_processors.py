from django.db.models import Sum

from .models import CartItem


def cart_info(request):
    """Adds `cart_count` (number of items) to every template for logged-in customers."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.role == "customer":
        total = CartItem.objects.filter(cart__user=user).aggregate(total=Sum("quantity"))["total"]
        return {"cart_count": total or 0}
    return {"cart_count": 0}

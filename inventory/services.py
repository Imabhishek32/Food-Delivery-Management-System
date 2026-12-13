"""Stock reservation / restoration. Both must be called inside a database transaction."""
from django.db import transaction

from orders.models import Order

from .models import Inventory


class InsufficientStock(Exception):
    pass


def reserve_stock(items):
    """Decrease stock for [(food_item, quantity), ...] or raise InsufficientStock.

    Rows are locked with SELECT ... FOR UPDATE in a fixed order (by id) so concurrent
    orders cannot oversell and cannot deadlock each other.
    """
    needed, names = {}, {}
    for food, qty in items:
        needed[food.pk] = needed.get(food.pk, 0) + qty
        names[food.pk] = food.name
    inventories = {
        inv.food_item_id: inv
        for inv in Inventory.objects.select_for_update().filter(food_item_id__in=needed.keys()).order_by("food_item_id")
    }
    for food_id, qty in needed.items():
        inv = inventories.get(food_id)
        available = inv.quantity if inv else 0
        if available == 0:
            raise InsufficientStock(f"'{names[food_id]}' is out of stock.")
        if available < qty:
            raise InsufficientStock(f"Only {available} of '{names[food_id]}' left in stock.")
    for food_id, qty in needed.items():
        inv = inventories[food_id]
        inv.quantity -= qty
        inv.save()


@transaction.atomic
def restore_stock(order):
    """Give the stock of a cancelled order back - at most once per order."""
    locked = Order.objects.select_for_update().get(pk=order.pk)
    if locked.stock_restored:
        order.stock_restored = True
        return False
    for item in locked.items.all():
        if item.food_item_id is None:
            continue
        inv = Inventory.objects.select_for_update().filter(food_item_id=item.food_item_id).first()
        if inv:
            inv.quantity += item.quantity
            inv.save()
    locked.stock_restored = True
    locked.save(update_fields=["stock_restored", "updated_at"])
    order.stock_restored = True
    return True


def low_stock_queryset(queryset=None):
    queryset = queryset if queryset is not None else Inventory.objects.all()
    return queryset.filter(status=Inventory.Status.LOW_STOCK)

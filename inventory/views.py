from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.utils import paginate
from restaurants.utils import owner_restaurant

from .forms import StockForm
from .models import Inventory


@role_required("owner")
def manage_inventory(request):
    restaurant = owner_restaurant(request.user)
    if restaurant is None:
        messages.info(request, "Please create your restaurant profile first.")
        return redirect("restaurants:profile")
    qs = Inventory.objects.filter(food_item__restaurant=restaurant).select_related("food_item", "food_item__category")
    status = request.GET.get("status", "")
    if status in dict(Inventory.Status.choices):
        qs = qs.filter(status=status)
    counts = {
        "low": Inventory.objects.filter(food_item__restaurant=restaurant, status="low_stock").count(),
        "out": Inventory.objects.filter(food_item__restaurant=restaurant, status="out_of_stock").count(),
    }
    return render(request, "restaurant/manage_inventory.html", {
        "page_obj": paginate(request, qs.order_by("food_item__name"), 10),
        "status": status, "counts": counts, "statuses": Inventory.Status.choices,
    })


@role_required("owner")
@require_POST
def update_stock(request, pk):
    inventory = get_object_or_404(Inventory, pk=pk, food_item__restaurant__owner=request.user)  # ownership check
    form = StockForm(request.POST)
    if form.is_valid():
        inventory.quantity = form.cleaned_data["quantity"]
        inventory.minimum_stock = form.cleaned_data["minimum_stock"]
        inventory.save()
        messages.success(request, f"Stock for '{inventory.food_item.name}' updated.")
    else:
        messages.error(request, "Enter valid whole numbers (0 or more).")
    return redirect("inventory:manage")

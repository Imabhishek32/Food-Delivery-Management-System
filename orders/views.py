from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from cart import services as cart_services
from cart.views import COUPON_SESSION_KEY
from core.decorators import role_required
from core.utils import paginate
from restaurants.utils import owner_restaurant

from .forms import CheckoutForm
from .models import Order
from .services import ALLOWED_TRANSITIONS, OrderError, OrderPermissionError, change_status, place_order


@role_required("customer")
def checkout(request):
    code = request.session.get(COUPON_SESSION_KEY)
    summary = cart_services.cart_summary(request.user, code)
    if not summary["items"]:
        messages.info(request, "Your cart is empty.")
        return redirect("cart:view")
    if not request.user.addresses.exists():
        messages.info(request, "Please add a delivery address to continue.")
        return redirect(f"{reverse('accounts:address_add')}?next=checkout")
    form = CheckoutForm(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            order = place_order(
                user=request.user, address=form.cleaned_data["address"],
                payment_method=form.cleaned_data["payment_method"], coupon_code=code or "",
                notes=form.cleaned_data["notes"],
            )
        except OrderError as exc:
            messages.error(request, str(exc))
            return redirect("cart:view")
        request.session.pop(COUPON_SESSION_KEY, None)
        if order.payment_method == Order.PaymentMethod.RAZORPAY:
            return redirect("payments:pay", order_number=order.order_number)
        messages.success(request, f"Order {order.order_number} placed! Pay cash on delivery.")
        return redirect("orders:tracking", order_number=order.order_number)
    return render(request, "customer/checkout.html", {"summary": summary, "form": form})


@role_required("customer", "admin")
def order_tracking(request, order_number):
    qs = Order.objects.select_related("restaurant").prefetch_related("items", "status_history")
    if request.user.role == "customer":
        qs = qs.filter(customer=request.user)
    order = get_object_or_404(qs, order_number=order_number)
    steps = [Order.Status.PENDING, Order.Status.CONFIRMED, Order.Status.PREPARING, Order.Status.READY,
             Order.Status.OUT_FOR_DELIVERY, Order.Status.DELIVERED]
    current = steps.index(order.status) if order.status in steps else -1
    return render(request, "customer/order_tracking.html", {
        "order": order, "steps": [(s.value, s.label) for s in steps], "current_index": current,
        "can_pay": (order.payment_method == Order.PaymentMethod.RAZORPAY
                    and order.payment_status in (Order.PaymentStatus.PENDING, Order.PaymentStatus.FAILED)
                    and order.status != Order.Status.CANCELLED),
    })


@role_required("customer")
def order_history(request):
    qs = Order.objects.filter(customer=request.user).select_related("restaurant")
    status = request.GET.get("status", "")
    if status in Order.Status.values:
        qs = qs.filter(status=status)
    return render(request, "customer/order_history.html", {
        "page_obj": paginate(request, qs, 8), "status": status, "statuses": Order.Status.choices,
    })


@role_required("customer")
@require_POST
def cancel_order(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    try:
        change_status(order.pk, Order.Status.CANCELLED, request.user,
                      note=request.POST.get("reason", "Cancelled by customer")[:300] or "Cancelled by customer")
        messages.success(request, "Your order has been cancelled.")
    except OrderPermissionError as exc:
        messages.error(request, str(exc))
    except OrderError as exc:
        messages.error(request, str(exc))
    return redirect("orders:tracking", order_number=order.order_number)


# ------------------------------------------------------ restaurant owner views
@role_required("owner")
def manage_orders(request):
    restaurant = owner_restaurant(request.user)
    if restaurant is None:
        messages.info(request, "Please create your restaurant profile first.")
        return redirect("restaurants:profile")
    qs = Order.objects.filter(restaurant=restaurant).prefetch_related("items")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status in Order.Status.values:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(order_number__icontains=q) | Q(customer_name__icontains=q))
    return render(request, "restaurant/manage_orders.html", {
        "page_obj": paginate(request, qs, 10), "status": status, "q": q, "statuses": Order.Status.choices,
        "transitions": {k.value: [(s.value, s.label) for s in v] for k, v in ALLOWED_TRANSITIONS.items()},
    })


@role_required("owner", "admin")
@require_POST
def update_status(request, pk):
    order = get_object_or_404(Order, pk=pk)
    new_status = request.POST.get("status", "")
    try:
        change_status(order.pk, new_status, request.user, note=request.POST.get("note", ""))
        messages.success(request, f"Order {order.order_number} updated.")
    except OrderPermissionError as exc:
        messages.error(request, str(exc))
    except OrderError as exc:
        messages.error(request, str(exc))
    return redirect("dashboard:manage_orders" if request.user.role == "admin" else "orders:manage")

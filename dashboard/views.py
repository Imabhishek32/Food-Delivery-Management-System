from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from core.decorators import role_required
from core.utils import paginate, safe_next_url
from food.models import FoodCategory, FoodItem
from inventory.models import Inventory
from notifications.services import send_contact_message
from orders.models import Order, OrderItem
from orders.services import ALLOWED_TRANSITIONS
from payments.models import Payment
from restaurants.models import Restaurant
from restaurants.utils import owner_restaurant

from .forms import ContactForm

S = Order.Status


# ------------------------------------------------------------------ helpers
def _aware_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def daily_series(orders, start_date, end_date):
    """Per-day order counts and delivered revenue between two dates (inclusive).

    Grouping is done in Python so it works on MySQL without timezone tables loaded.
    """
    start, end = _aware_start(start_date), _aware_start(end_date + timedelta(days=1))
    days = [start_date + timedelta(d) for d in range((end_date - start_date).days + 1)]
    rows = {d: {"orders": 0, "delivered": 0, "revenue": Decimal("0.00")} for d in days}
    for created, total, status in orders.filter(created_at__gte=start, created_at__lt=end) \
            .values_list("created_at", "total", "status"):
        bucket = rows[timezone.localtime(created).date()]
        bucket["orders"] += 1
        if status == S.DELIVERED:
            bucket["delivered"] += 1
            bucket["revenue"] += total
    table = [{"date": d, **rows[d]} for d in days]
    chart = {
        "labels": [d.strftime("%d %b") for d in days],
        "revenue": [float(rows[d]["revenue"]) for d in days],
        "orders": [rows[d]["orders"] for d in days],
    }
    return table, chart


def _revenue(orders):
    return orders.filter(status=S.DELIVERED).aggregate(t=Sum("total"))["t"] or Decimal("0.00")


def _status_chart(orders):
    counts = dict(orders.values_list("status").annotate(n=Count("id")))
    return {"labels": [label for _, label in S.choices], "data": [counts.get(v, 0) for v, _ in S.choices]}


# ------------------------------------------------------------- public pages
def home(request):
    restaurants = (Restaurant.objects.filter(status=Restaurant.Status.APPROVED)
                   .annotate(avg_rating=Avg("reviews__rating"))
                   .order_by("-is_featured", "-created_at")[:6])
    foods = (FoodItem.objects.filter(is_available=True, restaurant__status=Restaurant.Status.APPROVED,
                                     inventory__quantity__gt=0)
             .select_related("restaurant", "category", "inventory").order_by("-created_at")[:8])
    return render(request, "public/index.html", {
        "restaurants": restaurants, "foods": foods,
        "categories": FoodCategory.objects.filter(is_active=True),
    })


def about(request):
    return render(request, "public/about.html")


def contact(request):
    form = ContactForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        send_contact_message(**form.cleaned_data)
        messages.success(request, "Thanks! Your message has been sent. We'll get back to you soon.")
        return redirect("dashboard:contact")
    return render(request, "public/contact.html", {"form": form})


@login_required
def panel(request):
    target = {"customer": "dashboard:customer", "owner": "dashboard:restaurant", "admin": "dashboard:admin"}
    return redirect(target.get(request.user.role, "dashboard:home"))


# ------------------------------------------------------------------ customer
@role_required("customer")
def customer_dashboard(request):
    orders = Order.objects.filter(customer=request.user)
    return render(request, "customer/customer_dashboard.html", {
        "total_orders": orders.count(),
        "active_orders": orders.exclude(status__in=[S.DELIVERED, S.CANCELLED]).count(),
        "total_spent": _revenue(orders),
        "recent_orders": orders.select_related("restaurant")[:5],
        "default_address": request.user.addresses.filter(is_default=True).first() or request.user.addresses.first(),
    })


# ---------------------------------------------------------- restaurant owner
@role_required("owner")
def restaurant_dashboard(request):
    restaurant = owner_restaurant(request.user)
    if restaurant is None:
        messages.info(request, "Welcome! Start by creating your restaurant profile.")
        return redirect("restaurants:profile")
    orders = Order.objects.filter(restaurant=restaurant)
    today_start = _aware_start(timezone.localdate())
    table, chart = daily_series(orders, timezone.localdate() - timedelta(days=6), timezone.localdate())
    return render(request, "restaurant/restaurant_dashboard.html", {
        "restaurant": restaurant,
        "pending_orders": orders.filter(status=S.PENDING).count(),
        "today_orders": orders.filter(created_at__gte=today_start).count(),
        "total_revenue": _revenue(orders),
        "food_count": FoodItem.objects.filter(restaurant=restaurant).count(),
        "low_stock": Inventory.objects.filter(food_item__restaurant=restaurant,
                                              status__in=["low_stock", "out_of_stock"]).count(),
        "recent_orders": orders.prefetch_related("items")[:6], "chart": chart,
    })


def _parse_date(value, default):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return default


@role_required("owner")
def sales_report(request):
    restaurant = owner_restaurant(request.user)
    if restaurant is None:
        messages.info(request, "Please create your restaurant profile first.")
        return redirect("restaurants:profile")
    today = timezone.localdate()
    end = min(_parse_date(request.GET.get("to"), today), today)
    start = _parse_date(request.GET.get("from"), end - timedelta(days=29))
    if start > end:
        start = end
    if (end - start).days > 365:
        start = end - timedelta(days=365)
    orders = Order.objects.filter(restaurant=restaurant)
    table, chart = daily_series(orders, start, end)
    delivered = [r for r in table if r["delivered"]]
    top_items = (OrderItem.objects.filter(order__restaurant=restaurant, order__status=S.DELIVERED,
                                          order__created_at__gte=_aware_start(start),
                                          order__created_at__lt=_aware_start(end + timedelta(days=1)))
                 .values("food_name").annotate(qty=Sum("quantity"), revenue=Sum("line_total"))
                 .order_by("-qty")[:10])
    return render(request, "restaurant/sales_report.html", {
        "start": start, "end": end, "table": [r for r in table if r["orders"]][::-1], "chart": chart,
        "total_orders": sum(r["orders"] for r in table),
        "delivered_orders": sum(r["delivered"] for r in table),
        "revenue": sum((r["revenue"] for r in table), Decimal("0.00")), "top_items": top_items,
        "has_sales": bool(delivered),
    })


# --------------------------------------------------------------------- admin
@role_required("admin")
def admin_dashboard(request):
    orders = Order.objects.all()
    table, chart = daily_series(orders, timezone.localdate() - timedelta(days=13), timezone.localdate())
    return render(request, "admin/admin_dashboard.html", {
        "total_customers": User.objects.filter(role=User.Role.CUSTOMER).count(),
        "total_restaurants": Restaurant.objects.count(),
        "pending_restaurants": Restaurant.objects.filter(status=Restaurant.Status.PENDING).count(),
        "total_food": FoodItem.objects.count(),
        "total_orders": orders.count(),
        "total_revenue": _revenue(orders),
        "pending_orders": orders.filter(status=S.PENDING).count(),
        "completed_orders": orders.filter(status=S.DELIVERED).count(),
        "low_stock": Inventory.objects.filter(status="low_stock").count(),
        "out_of_stock": Inventory.objects.filter(status="out_of_stock").count(),
        "recent_orders": orders.select_related("restaurant")[:8],
        "chart": chart, "status_chart": _status_chart(orders),
    })


@role_required("admin")
def manage_customers(request):
    role = request.GET.get("role", "customer")
    if role not in ("customer", "owner"):
        role = "customer"
    qs = User.objects.filter(role=role).order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                       | Q(phone__icontains=q))
    return render(request, "admin/manage_customers.html", {"page_obj": paginate(request, qs, 10), "q": q,
                                                           "role": role})


@role_required("admin")
@require_POST
def toggle_user(request, pk):
    user = get_object_or_404(User, pk=pk, role__in=[User.Role.CUSTOMER, User.Role.OWNER])
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    messages.success(request, f"{user.email} is now {'active' if user.is_active else 'deactivated'}.")
    return redirect(safe_next_url(request, reverse("dashboard:manage_customers")))


@role_required("admin")
def manage_restaurants(request):
    qs = Restaurant.objects.select_related("owner").order_by("-created_at")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status in Restaurant.Status.values:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(owner__email__icontains=q) | Q(city__icontains=q))
    return render(request, "admin/manage_restaurants.html", {
        "page_obj": paginate(request, qs, 10), "status": status, "q": q, "statuses": Restaurant.Status.choices,
    })


@role_required("admin")
@require_POST
def review_restaurant(request, pk):
    restaurant = get_object_or_404(Restaurant, pk=pk)
    action = request.POST.get("action")
    if action == "approve":
        restaurant.status = Restaurant.Status.APPROVED
    elif action == "reject":
        restaurant.status = Restaurant.Status.REJECTED
    elif action == "feature":
        restaurant.is_featured = not restaurant.is_featured
    else:
        messages.error(request, "Unknown action.")
        return redirect("dashboard:manage_restaurants")
    restaurant.save()
    messages.success(request, f"{restaurant.name} updated.")
    return redirect("dashboard:manage_restaurants")


@role_required("admin")
def manage_orders(request):
    qs = Order.objects.select_related("restaurant", "customer").order_by("-created_at")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status in Order.Status.values:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(order_number__icontains=q) | Q(customer_name__icontains=q) | Q(restaurant__name__icontains=q))
    return render(request, "admin/manage_orders.html", {
        "page_obj": paginate(request, qs, 10), "status": status, "q": q, "statuses": Order.Status.choices,
        "transitions": {k.value: [(s.value, s.label) for s in v] for k, v in ALLOWED_TRANSITIONS.items()},
    })


@role_required("admin")
def manage_food(request):
    qs = FoodItem.objects.select_related("restaurant", "category", "inventory").order_by("restaurant__name", "name")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(restaurant__name__icontains=q))
    return render(request, "admin/manage_food.html", {"page_obj": paginate(request, qs, 12), "q": q})


@role_required("admin")
def manage_inventory(request):
    qs = Inventory.objects.select_related("food_item", "food_item__restaurant").order_by("food_item__name")
    status = request.GET.get("status", "")
    if status in dict(Inventory.Status.choices):
        qs = qs.filter(status=status)
    return render(request, "admin/manage_inventory.html", {
        "page_obj": paginate(request, qs, 12), "status": status, "statuses": Inventory.Status.choices,
    })


@role_required("admin")
def manage_payments(request):
    qs = Payment.objects.select_related("order", "order__customer").order_by("-created_at")
    status = request.GET.get("status", "")
    method = request.GET.get("method", "")
    if status in Payment.Status.values:
        qs = qs.filter(status=status)
    if method in ("cod", "razorpay"):
        qs = qs.filter(method=method)
    total_paid = Payment.objects.filter(status=Payment.Status.PAID).aggregate(t=Sum("amount"))["t"] or Decimal("0")
    return render(request, "admin/manage_payments.html", {
        "page_obj": paginate(request, qs, 12), "status": status, "method": method,
        "statuses": Payment.Status.choices, "total_paid": total_paid,
    })

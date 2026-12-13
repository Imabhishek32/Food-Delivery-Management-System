from django.contrib import messages
from django.db.models import Avg, Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.utils import paginate
from food.models import FoodCategory, FoodItem
from orders.models import Order

from .forms import RestaurantForm, ReviewForm
from .models import Restaurant, Review
from .utils import owner_restaurant


def _with_rating(qs):
    return qs.annotate(avg_rating=Avg("reviews__rating"), review_count=Count("reviews", distinct=True))


def restaurant_list(request):
    qs = _with_rating(Restaurant.objects.filter(status=Restaurant.Status.APPROVED))
    q = request.GET.get("q", "").strip()
    city = request.GET.get("city", "").strip()
    cuisine = request.GET.get("cuisine", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(cuisine__icontains=q) | Q(description__icontains=q))
    if city:
        qs = qs.filter(city__iexact=city)
    if cuisine:
        qs = qs.filter(cuisine__icontains=cuisine)
    page = paginate(request, qs.order_by("-is_featured", "name"), 9)
    cities = (Restaurant.objects.filter(status=Restaurant.Status.APPROVED)
              .order_by("city").values_list("city", flat=True).distinct())
    return render(request, "public/restaurants.html", {
        "page_obj": page, "q": q, "city": city, "cuisine": cuisine, "cities": cities,
    })


def restaurant_detail(request, slug):
    restaurant = get_object_or_404(_with_rating(Restaurant.objects.all()), slug=slug)
    is_owner_preview = request.user.is_authenticated and (
        restaurant.owner_id == request.user.id or request.user.role == "admin")
    if not restaurant.is_approved and not is_owner_preview:
        raise Http404("Restaurant not found.")
    foods = FoodItem.objects.filter(restaurant=restaurant).select_related("category", "inventory")
    if not is_owner_preview:
        foods = foods.filter(is_available=True)
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    if q:
        foods = foods.filter(Q(name__icontains=q) | Q(description__icontains=q))
    if category:
        foods = foods.filter(category__slug=category)
    categories = FoodCategory.objects.filter(food_items__restaurant=restaurant, is_active=True).distinct()
    can_review = (
        request.user.is_authenticated and request.user.role == "customer"
        and Order.objects.filter(customer=request.user, restaurant=restaurant, status="delivered").exists()
    )
    return render(request, "public/restaurant_detail.html", {
        "restaurant": restaurant, "foods": foods, "categories": categories, "q": q,
        "active_category": category, "reviews": restaurant.reviews.select_related("customer")[:10],
        "can_review": can_review, "review_form": ReviewForm(),
    })


@role_required("customer")
@require_POST
def add_review(request, slug):
    restaurant = get_object_or_404(Restaurant, slug=slug, status=Restaurant.Status.APPROVED)
    if not Order.objects.filter(customer=request.user, restaurant=restaurant, status="delivered").exists():
        messages.error(request, "You can review a restaurant after receiving an order from it.")
        return redirect("restaurants:detail", slug=slug)
    form = ReviewForm(request.POST)
    if form.is_valid():
        Review.objects.update_or_create(
            restaurant=restaurant, customer=request.user,
            defaults={"rating": form.cleaned_data["rating"], "comment": form.cleaned_data["comment"]},
        )
        messages.success(request, "Thanks for your review!")
    else:
        messages.error(request, "Please provide a rating between 1 and 5.")
    return redirect("restaurants:detail", slug=slug)


@role_required("owner")
def restaurant_profile(request):
    restaurant = owner_restaurant(request.user)
    form = RestaurantForm(request.POST if request.method == "POST" else None,
                          request.FILES if request.method == "POST" else None, instance=restaurant)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.owner = request.user
        creating = obj.pk is None
        obj.save()
        if creating:
            messages.success(request, "Restaurant created! It will be visible once an admin approves it.")
        else:
            messages.success(request, "Restaurant profile updated.")
        return redirect("dashboard:restaurant")
    return render(request, "restaurant/restaurant_profile.html", {"form": form, "restaurant": restaurant})

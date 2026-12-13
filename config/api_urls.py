"""Aggregates every app's REST API routes under /api/."""
from django.urls import include, path

urlpatterns = [
    path("", include("accounts.api_urls")),
    path("", include("restaurants.api_urls")),
    path("", include("food.api_urls")),
    path("", include("cart.api_urls")),
    path("", include("orders.api_urls")),
    path("", include("payments.api_urls")),
    path("", include("inventory.api_urls")),
]

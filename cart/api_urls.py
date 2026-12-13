from django.urls import path

from . import api_views

urlpatterns = [
    path("cart/", api_views.CartAPIView.as_view(), name="api-cart"),
    path("cart/add/", api_views.CartAddAPIView.as_view(), name="api-cart-add"),
    path("cart/update/", api_views.CartUpdateAPIView.as_view(), name="api-cart-update"),
    path("cart/remove/", api_views.CartRemoveAPIView.as_view(), name="api-cart-remove"),
]

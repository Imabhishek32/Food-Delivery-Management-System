from django.urls import path

from . import views

app_name = "cart"

urlpatterns = [
    path("", views.cart_view, name="view"),
    path("add/", views.add_to_cart, name="add"),
    path("update/", views.update_cart, name="update"),
    path("remove/", views.remove_from_cart, name="remove"),
    path("clear/", views.clear_cart, name="clear"),
    path("coupon/apply/", views.apply_coupon, name="apply_coupon"),
    path("coupon/remove/", views.remove_coupon, name="remove_coupon"),
]

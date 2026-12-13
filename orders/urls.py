from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("checkout/", views.checkout, name="checkout"),
    path("history/", views.order_history, name="history"),
    path("manage/", views.manage_orders, name="manage"),
    path("manage/<int:pk>/status/", views.update_status, name="update_status"),
    path("track/<str:order_number>/", views.order_tracking, name="tracking"),
    path("track/<str:order_number>/cancel/", views.cancel_order, name="cancel"),
]

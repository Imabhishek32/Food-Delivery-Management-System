from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
    path("panel/", views.panel, name="panel"),
    path("panel/customer/", views.customer_dashboard, name="customer"),
    path("panel/restaurant/", views.restaurant_dashboard, name="restaurant"),
    path("panel/restaurant/sales/", views.sales_report, name="sales_report"),
    path("panel/admin/", views.admin_dashboard, name="admin"),
    path("panel/admin/customers/", views.manage_customers, name="manage_customers"),
    path("panel/admin/customers/<int:pk>/toggle/", views.toggle_user, name="toggle_user"),
    path("panel/admin/restaurants/", views.manage_restaurants, name="manage_restaurants"),
    path("panel/admin/restaurants/<int:pk>/review/", views.review_restaurant, name="review_restaurant"),
    path("panel/admin/orders/", views.manage_orders, name="manage_orders"),
    path("panel/admin/food/", views.manage_food, name="manage_food"),
    path("panel/admin/inventory/", views.manage_inventory, name="manage_inventory"),
    path("panel/admin/payments/", views.manage_payments, name="manage_payments"),
]

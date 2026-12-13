from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.manage_inventory, name="manage"),
    path("<int:pk>/update/", views.update_stock, name="update"),
]

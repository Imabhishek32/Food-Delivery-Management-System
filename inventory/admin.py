from django.contrib import admin

from .models import Inventory


@admin.register(Inventory)
class InventoryAdmin(admin.ModelAdmin):
    list_display = ("food_item", "quantity", "minimum_stock", "status", "updated_at")
    list_filter = ("status",)
    search_fields = ("food_item__name", "food_item__restaurant__name")

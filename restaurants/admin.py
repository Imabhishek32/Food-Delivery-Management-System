from django.contrib import admin

from .models import Restaurant, Review


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "city", "status", "is_open", "is_featured", "created_at")
    list_filter = ("status", "is_open", "is_featured", "city")
    search_fields = ("name", "owner__email", "city")
    list_editable = ("status", "is_featured")
    prepopulated_fields = {}


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("restaurant", "customer", "rating", "created_at")
    list_filter = ("rating",)

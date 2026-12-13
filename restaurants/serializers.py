from rest_framework import serializers

from .models import Restaurant, Review


class RestaurantSerializer(serializers.ModelSerializer):
    avg_rating = serializers.SerializerMethodField()
    owner_email = serializers.EmailField(source="owner.email", read_only=True)

    class Meta:
        model = Restaurant
        fields = ("id", "name", "slug", "description", "cuisine", "phone", "email", "address_line", "city",
                  "state", "postal_code", "logo", "cover_image", "opening_time", "closing_time", "is_open",
                  "delivery_fee", "min_order_amount", "avg_delivery_minutes", "status", "is_featured",
                  "avg_rating", "owner_email", "created_at")
        read_only_fields = ("id", "slug", "status", "is_featured", "owner_email", "created_at")

    def get_avg_rating(self, obj):
        value = getattr(obj, "avg_rating", None)
        return round(value, 2) if value is not None else None


class ReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = Review
        fields = ("id", "restaurant", "customer", "rating", "comment", "created_at")
        read_only_fields = ("id", "customer", "created_at")

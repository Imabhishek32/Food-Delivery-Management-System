from rest_framework import serializers

from food.models import FoodItem

from .models import Inventory


class InventorySerializer(serializers.ModelSerializer):
    # Declared explicitly so POST acts as "create or set the stock record" for a food item.
    food_item = serializers.PrimaryKeyRelatedField(queryset=FoodItem.objects.select_related("restaurant"))
    food_name = serializers.CharField(source="food_item.name", read_only=True)

    class Meta:
        model = Inventory
        fields = ("id", "food_item", "food_name", "quantity", "minimum_stock", "status", "updated_at")
        read_only_fields = ("id", "status", "updated_at")

    def validate_food_item(self, value):
        user = self.context["request"].user
        if user.role != "admin" and value.restaurant.owner_id != user.id:
            raise serializers.ValidationError("You can only manage stock of your own food items.")
        if self.instance and value.pk != self.instance.food_item_id:
            raise serializers.ValidationError("The food item of an inventory record cannot be changed.")
        return value

    def create(self, validated_data):
        food_item = validated_data.pop("food_item")
        inventory, _ = Inventory.objects.update_or_create(food_item=food_item, defaults=validated_data)
        return inventory

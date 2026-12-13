from rest_framework import serializers


class CartAddSerializer(serializers.Serializer):
    food_item = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, default=1)


class CartUpdateSerializer(serializers.Serializer):
    food_item = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=0)


class CartRemoveSerializer(serializers.Serializer):
    food_item = serializers.IntegerField(min_value=1)


def summary_to_dict(summary):
    """Turn cart_summary() output into plain JSON-friendly data."""
    return {
        "restaurant": summary["restaurant"].name if summary["restaurant"] else None,
        "items": [
            {"food_item": l["food_item_id"], "name": l["name"], "quantity": l["quantity"],
             "unit_price": l["unit_price"], "line_total": l["line_total"], "stock": l["stock"]}
            for l in summary["items"]
        ],
        "subtotal": summary["subtotal"], "delivery_fee": summary["delivery_fee"],
        "discount": summary["discount"], "total": summary["total"],
        "coupon": summary["coupon"].code if summary["coupon"] else None,
        "coupon_error": summary["coupon_error"], "item_count": summary["count"],
    }

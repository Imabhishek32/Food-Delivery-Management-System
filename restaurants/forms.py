from django import forms

from .models import Restaurant, Review


class RestaurantForm(forms.ModelForm):
    class Meta:
        model = Restaurant
        fields = ("name", "description", "cuisine", "phone", "email", "address_line", "city", "state",
                  "postal_code", "logo", "cover_image", "opening_time", "closing_time", "is_open",
                  "delivery_fee", "min_order_amount", "avg_delivery_minutes")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "opening_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "closing_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ("rating", "comment")
        widgets = {
            "rating": forms.Select(choices=[(i, f"{i} star{'s' if i > 1 else ''}") for i in range(5, 0, -1)]),
            "comment": forms.Textarea(attrs={"rows": 3}),
        }

from django import forms

from .models import Order


class CheckoutForm(forms.Form):
    address = forms.ModelChoiceField(queryset=None, empty_label=None, label="Delivery address",
                                     widget=forms.RadioSelect(attrs={"class": "form-check-input"}))
    payment_method = forms.ChoiceField(choices=Order.PaymentMethod.choices, initial=Order.PaymentMethod.RAZORPAY,
                                       widget=forms.RadioSelect(attrs={"class": "form-check-input"}))
    notes = forms.CharField(required=False, max_length=300, label="Delivery instructions",
                            widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["address"].queryset = user.addresses.all()  # only the user's own addresses
        default = user.addresses.filter(is_default=True).first() or user.addresses.first()
        if default:
            self.fields["address"].initial = default.pk

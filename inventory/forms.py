from django import forms


class StockForm(forms.Form):
    quantity = forms.IntegerField(min_value=0)
    minimum_stock = forms.IntegerField(min_value=0)

from django.urls import path

from . import api_views

urlpatterns = [
    path("payments/create/", api_views.PaymentCreateAPIView.as_view(), name="api-payment-create"),
    path("payments/verify/", api_views.PaymentVerifyAPIView.as_view(), name="api-payment-verify"),
]

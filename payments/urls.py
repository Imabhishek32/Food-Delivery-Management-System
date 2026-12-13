from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("pay/<str:order_number>/", views.pay, name="pay"),
    path("verify/", views.verify, name="verify"),
    path("failed/", views.failed, name="failed"),
    path("success/<str:order_number>/", views.payment_success, name="success"),
    path("failure/<str:order_number>/", views.payment_failure, name="failure"),
]

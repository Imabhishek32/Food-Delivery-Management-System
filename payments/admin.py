from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order", "method", "amount", "status", "razorpay_payment_id", "created_at")
    list_filter = ("method", "status")
    search_fields = ("order__order_number", "razorpay_order_id", "razorpay_payment_id")
    readonly_fields = ("razorpay_signature",)

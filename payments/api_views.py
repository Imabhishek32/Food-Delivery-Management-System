from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsCustomer
from orders.models import Order

from .serializers import PaymentCreateSerializer, PaymentSerializer, PaymentVerifySerializer
from .services import PaymentError, create_payment_order, verify_payment


class PaymentCreateAPIView(APIView):
    """POST /api/payments/create/  {"order_id": 1} -> Razorpay order details for the checkout widget."""
    permission_classes = [IsCustomer]

    def post(self, request):
        data = PaymentCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = get_object_or_404(Order, pk=data.validated_data["order_id"], customer=request.user)
        try:
            payment = create_payment_order(order, request.user)
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            "key_id": settings.RAZORPAY_KEY_ID, "razorpay_order_id": payment.razorpay_order_id,
            "amount": int(payment.amount * 100), "currency": payment.currency,
            "order_number": order.order_number,
        }, status=status.HTTP_201_CREATED)


class PaymentVerifyAPIView(APIView):
    """POST /api/payments/verify/ with the three values returned by Razorpay checkout."""
    permission_classes = [IsCustomer]

    def post(self, request):
        data = PaymentVerifySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            payment, ok = verify_payment(user=request.user, **data.validated_data)
        except PaymentError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if not ok:
            return Response({"detail": "Payment verification failed."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(PaymentSerializer(payment).data)

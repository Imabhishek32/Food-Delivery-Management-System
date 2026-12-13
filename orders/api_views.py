from django.db.models import Q
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.permissions import IsCustomer

from .models import Order
from .serializers import OrderCreateSerializer, OrderSerializer, OrderStatusSerializer
from .services import OrderError, OrderPermissionError, change_status, place_order


class OrderViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                   viewsets.GenericViewSet):
    """POST /api/orders/  GET /api/orders/  GET /api/orders/<id>/  PATCH /api/orders/<id>/status/"""
    serializer_class = OrderSerializer
    filterset_fields = ["status", "payment_status", "payment_method"]
    search_fields = ["order_number"]
    ordering_fields = ["created_at", "total"]

    def get_queryset(self):
        qs = Order.objects.select_related("restaurant").prefetch_related("items", "status_history")
        user = self.request.user
        if user.role == "admin":
            return qs
        if user.role == "owner":
            return qs.filter(restaurant__owner=user)
        return qs.filter(customer=user)

    def get_permissions(self):
        if self.action == "create":
            return [IsCustomer()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        serializer = OrderCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            order = place_order(user=request.user, address=serializer.address,
                                payment_method=data["payment_method"], coupon_code=data["coupon_code"],
                                notes=data["notes"])
        except OrderError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["patch"], url_path="status", url_name="status")
    def set_status(self, request, pk=None):
        order = self.get_object()  # restricted to the user's own orders by get_queryset
        serializer = OrderStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = change_status(order.pk, serializer.validated_data["status"], request.user,
                                    note=serializer.validated_data["note"])
        except OrderPermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except OrderError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OrderSerializer(updated).data)

from django.db.models import Avg, Q
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response

from core.permissions import IsAdminRole, IsOwner, IsOwnerOrAdmin

from .models import Restaurant
from .serializers import RestaurantSerializer


class IsRestaurantOwnerOrAdmin(BasePermission):
    """Object-level check: only the owning user (or an admin) may modify a restaurant."""

    def has_object_permission(self, request, view, obj):
        return request.user.role == "admin" or obj.owner_id == request.user.id


class RestaurantViewSet(viewsets.ModelViewSet):
    serializer_class = RestaurantSerializer
    filterset_fields = ["city", "cuisine", "is_open"]
    search_fields = ["name", "cuisine", "city", "description"]
    ordering_fields = ["name", "created_at", "delivery_fee"]

    def get_queryset(self):
        qs = Restaurant.objects.select_related("owner").annotate(avg_rating=Avg("reviews__rating")).order_by("name")
        user = self.request.user
        if user.is_authenticated and user.role == "admin":
            return qs
        condition = Q(status=Restaurant.Status.APPROVED)
        if user.is_authenticated and user.role == "owner":
            condition |= Q(owner=user)
        return qs.filter(condition)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [AllowAny()]
        if self.action == "create":
            return [IsOwner()]
        if self.action in ("approve", "reject"):
            return [IsAdminRole()]
        return [IsOwnerOrAdmin(), IsRestaurantOwnerOrAdmin()]

    def perform_create(self, serializer):
        if Restaurant.objects.filter(owner=self.request.user).exists():
            raise ValidationError({"detail": "You already have a restaurant."})
        serializer.save(owner=self.request.user, status=Restaurant.Status.PENDING)

    def _set_status(self, new_status):
        restaurant = self.get_object()
        restaurant.status = new_status
        restaurant.save(update_fields=["status", "updated_at"])
        return Response(self.get_serializer(restaurant).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._set_status(Restaurant.Status.APPROVED)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._set_status(Restaurant.Status.REJECTED)

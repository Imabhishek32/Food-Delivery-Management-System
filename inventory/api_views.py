from rest_framework import mixins, viewsets
from rest_framework.permissions import BasePermission

from core.permissions import IsOwnerOrAdmin

from .models import Inventory
from .serializers import InventorySerializer


class IsInventoryOwnerOrAdmin(BasePermission):
    def has_object_permission(self, request, view, obj):
        return request.user.role == "admin" or obj.food_item.restaurant.owner_id == request.user.id


class InventoryViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                       mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """GET /api/inventory/, POST /api/inventory/, GET|PUT|PATCH /api/inventory/<id>/"""
    serializer_class = InventorySerializer
    permission_classes = [IsOwnerOrAdmin, IsInventoryOwnerOrAdmin]
    filterset_fields = ["status"]
    search_fields = ["food_item__name"]

    def get_queryset(self):
        qs = Inventory.objects.select_related("food_item", "food_item__restaurant").order_by("food_item__name")
        user = self.request.user
        if user.role == "admin":
            return qs
        return qs.filter(food_item__restaurant__owner=user)

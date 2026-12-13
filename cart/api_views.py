from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsCustomer
from food.models import FoodItem

from . import services
from .serializers import CartAddSerializer, CartRemoveSerializer, CartUpdateSerializer, summary_to_dict
from .services import CartError


class CartBaseView(APIView):
    permission_classes = [IsCustomer]

    def cart_response(self, request, code=status.HTTP_200_OK):
        summary = services.cart_summary(request.user, request.query_params.get("coupon"))
        return Response(summary_to_dict(summary), status=code)


class CartAPIView(CartBaseView):
    def get(self, request):
        return self.cart_response(request)


class CartAddAPIView(CartBaseView):
    def post(self, request):
        data = CartAddSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        food = get_object_or_404(FoodItem.objects.select_related("restaurant", "inventory"),
                                 pk=data.validated_data["food_item"])
        try:
            services.add_to_cart(request.user, food, data.validated_data["quantity"])
        except CartError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return self.cart_response(request, status.HTTP_201_CREATED)


class CartUpdateAPIView(CartBaseView):
    def put(self, request):
        data = CartUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            services.set_quantity(request.user, data.validated_data["food_item"], data.validated_data["quantity"])
        except CartError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return self.cart_response(request)


class CartRemoveAPIView(CartBaseView):
    def delete(self, request):
        data = CartRemoveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            services.remove_item(request.user, data.validated_data["food_item"])
        except CartError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return self.cart_response(request)

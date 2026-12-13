"""Small helpers that build test data (used by every app's tests)."""
from decimal import Decimal

from accounts.models import Address, User
from food.models import FoodCategory, FoodItem
from restaurants.models import Restaurant

PASSWORD = "StrongPass123!"


def make_user(email="customer@example.com", role="customer", **extra):
    first_name = extra.pop("first_name", "Test")
    return User.objects.create_user(email=email, password=PASSWORD, role=role, first_name=first_name, **extra)


def make_restaurant(owner=None, status="approved", **extra):
    owner = owner or make_user(email=f"owner{User.objects.count()}@example.com", role="owner")
    values = dict(name="Test Kitchen", phone="9876543210", address_line="1 Main St", city="Nashik",
                  state="Maharashtra", postal_code="422001", delivery_fee=Decimal("30.00"),
                  min_order_amount=Decimal("0.00"), status=status)
    values.update(extra)
    return Restaurant.objects.create(owner=owner, **values)


def make_category(name="Burger"):
    return FoodCategory.objects.get_or_create(name=name)[0]


def make_food(restaurant, name="Cheese Burger", price="100.00", stock=10, category=None, **extra):
    food = FoodItem.objects.create(restaurant=restaurant, category=category or make_category(), name=name,
                                   price=Decimal(price), **extra)
    inventory = food.inventory  # created automatically by a post_save signal
    inventory.quantity = stock
    inventory.save()
    return food


def make_address(user, **extra):
    values = dict(label="Home", line1="Elm Street 23", city="Nashik", state="Maharashtra",
                  postal_code="422001", phone="9876543210", is_default=True)
    values.update(extra)
    return Address.objects.create(user=user, **values)

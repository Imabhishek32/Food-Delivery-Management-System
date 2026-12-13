"""python manage.py seed_data  -> creates demo users, restaurants, menu items, stock and coupons."""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Address, User
from food.models import FoodCategory, FoodItem
from orders.models import Coupon
from restaurants.models import Restaurant

DEMO_PASSWORD = "Demo@12345"

CATEGORIES = [("Bakery", "bi-cake2"), ("Burger", "bi-basket"), ("Beverage", "bi-cup-straw"),
              ("Chicken", "bi-egg-fried"), ("Pizza", "bi-pie-chart"), ("Seafood", "bi-water"),
              ("Rice & Noodles", "bi-bowl"), ("Dessert", "bi-cookie")]

RESTAURANTS = [
    {"email": "owner1@foodmeal.com", "first": "Rahul", "name": "Burger Barn", "cuisine": "American, Fast Food",
     "city": "Nashik", "fee": "30.00", "min": "100.00", "featured": True, "foods": [
         ("Burger", "Fish Burger", "Crispy fish fillet, tartar sauce and fries.", "199.00", 15, False, 40),
         ("Burger", "Beef Burger", "Juicy grilled patty with lettuce and tomato.", "229.00", 15, False, 30),
         ("Burger", "Cheese Burger", "Double cheese, caramelised onions, special sauce.", "179.00", 15, False, 3),
         ("Beverage", "Cold Coffee", "Chilled coffee with ice cream.", "99.00", 0, True, 50),
         ("Chicken", "Fried Chicken Bucket", "Eight crunchy pieces with dip.", "449.00", 10, False, 0)]},
    {"email": "owner2@foodmeal.com", "first": "Priya", "name": "Pizza Palace", "cuisine": "Italian, Pizza",
     "city": "Nashik", "fee": "40.00", "min": "200.00", "featured": True, "foods": [
         ("Pizza", "Pepperoni Pizza", "Mozzarella and spicy pepperoni on a thin crust.", "349.00", 0, False, 25),
         ("Pizza", "Vegan Pizza", "Plant-based cheese with roasted vegetables.", "329.00", 10, True, 20),
         ("Pizza", "Margherita", "Classic tomato, basil and mozzarella.", "249.00", 0, True, 35),
         ("Bakery", "Garlic Bread", "Toasted with herb butter.", "119.00", 0, True, 60),
         ("Dessert", "Choco Lava Cake", "Warm cake with a molten centre.", "99.00", 0, True, 4)]},
    {"email": "owner3@foodmeal.com", "first": "Kenji", "name": "Tokyo Bowl", "cuisine": "Japanese, Asian",
     "city": "Mumbai", "fee": "35.00", "min": "150.00", "featured": False, "foods": [
         ("Rice & Noodles", "Japan Ramen", "Rich broth, noodles, soft egg and spring onion.", "299.00", 0, False, 18),
         ("Rice & Noodles", "Fried Rice", "Wok-tossed rice with vegetables and egg.", "189.00", 0, False, 45),
         ("Seafood", "Prawn Tempura", "Crispy prawns with dipping sauce.", "379.00", 5, False, 12),
         ("Beverage", "Iced Green Tea", "Lightly sweetened.", "89.00", 0, True, 80)]},
]


class Command(BaseCommand):
    help = "Create demo data (idempotent: safe to run more than once)."

    @transaction.atomic
    def handle(self, *args, **options):
        categories = {}
        for name, icon in CATEGORIES:
            categories[name], _ = FoodCategory.objects.get_or_create(name=name, defaults={"icon": icon})

        admin, created = User.objects.get_or_create(
            email="admin@foodmeal.com",
            defaults={"first_name": "Site", "last_name": "Admin", "role": "admin", "is_staff": True,
                      "is_superuser": True})
        if created:
            admin.set_password(DEMO_PASSWORD)
            admin.save()

        customer, created = User.objects.get_or_create(
            email="customer@foodmeal.com",
            defaults={"first_name": "Zack", "last_name": "Customer", "role": "customer", "phone": "9876543210"})
        if created:
            customer.set_password(DEMO_PASSWORD)
            customer.save()
        if not customer.addresses.exists():
            Address.objects.create(user=customer, label="Home", line1="Elm Street, 23", city="Nashik",
                                   state="Maharashtra", postal_code="422001", phone="9876543210", is_default=True)

        for data in RESTAURANTS:
            owner, created = User.objects.get_or_create(
                email=data["email"], defaults={"first_name": data["first"], "role": "owner", "phone": "9123456780"})
            if created:
                owner.set_password(DEMO_PASSWORD)
                owner.save()
            restaurant, _ = Restaurant.objects.get_or_create(owner=owner, defaults={
                "name": data["name"], "cuisine": data["cuisine"], "city": data["city"], "state": "Maharashtra",
                "address_line": "Main Road", "postal_code": "422001", "phone": "9123456780",
                "description": f"{data['name']} serves freshly made {data['cuisine'].lower()} food.",
                "delivery_fee": Decimal(data["fee"]), "min_order_amount": Decimal(data["min"]),
                "status": Restaurant.Status.APPROVED, "is_featured": data["featured"]})
            for cat, name, desc, price, discount, veg, stock in data["foods"]:
                food, food_created = FoodItem.objects.get_or_create(restaurant=restaurant, name=name, defaults={
                    "category": categories[cat], "description": desc, "price": Decimal(price),
                    "discount_percent": discount, "is_veg": veg})
                if food_created:
                    inventory = food.inventory  # created by the post_save signal
                    inventory.quantity = stock
                    inventory.minimum_stock = 5
                    inventory.save()

        now = timezone.now()
        Coupon.objects.get_or_create(code="WELCOME20", defaults={
            "description": "20% off (up to Rs. 150) on orders above Rs. 200", "discount_type": "percent",
            "value": Decimal("20"), "min_order_amount": Decimal("200"), "max_discount": Decimal("150"),
            "valid_until": now + timedelta(days=365)})
        Coupon.objects.get_or_create(code="FLAT50", defaults={
            "description": "Flat Rs. 50 off on orders above Rs. 300", "discount_type": "flat",
            "value": Decimal("50"), "min_order_amount": Decimal("300"), "valid_until": now + timedelta(days=365)})

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"  Admin     : admin@foodmeal.com    / {DEMO_PASSWORD}")
        self.stdout.write(f"  Owners    : owner1@foodmeal.com, owner2@foodmeal.com, owner3@foodmeal.com / {DEMO_PASSWORD}")
        self.stdout.write(f"  Customer  : customer@foodmeal.com / {DEMO_PASSWORD}")
        self.stdout.write("  Coupons   : WELCOME20, FLAT50")

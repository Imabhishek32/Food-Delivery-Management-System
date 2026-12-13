from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from core.factories import make_address, make_food, make_restaurant, make_user
from cart.services import add_to_cart
from orders.services import place_order

from .models import Inventory
from .services import InsufficientStock, reserve_stock, restore_stock


class InventoryLogicTests(TestCase):
    def setUp(self):
        self.restaurant = make_restaurant()
        self.food = make_food(self.restaurant, stock=10)

    def test_status_follows_quantity(self):
        inventory = self.food.inventory
        inventory.minimum_stock = 5
        for quantity, status in ((20, "in_stock"), (5, "low_stock"), (1, "low_stock"), (0, "out_of_stock")):
            inventory.quantity = quantity
            inventory.save()
            inventory.refresh_from_db()
            self.assertEqual(inventory.status, status)

    def test_reserve_stock_decreases_and_validates(self):
        reserve_stock([(self.food, 4)])
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 6)
        with self.assertRaises(InsufficientStock):
            reserve_stock([(self.food, 7)])
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 6)  # unchanged after a failed reservation

    def test_out_of_stock_cannot_be_reserved(self):
        empty = make_food(self.restaurant, name="Empty", stock=0)
        with self.assertRaises(InsufficientStock):
            reserve_stock([(empty, 1)])

    def test_stock_is_restored_only_once(self):
        customer = make_user("c@example.com")
        address = make_address(customer)
        add_to_cart(customer, self.food, 3)
        order = place_order(user=customer, address=address, payment_method="cod")
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 7)
        self.assertTrue(restore_stock(order))
        self.assertFalse(restore_stock(order))  # second call must not add stock again
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 10)

    def test_low_stock_items_identified(self):
        inventory = self.food.inventory
        inventory.quantity = 2
        inventory.save()
        self.assertEqual(Inventory.objects.filter(status="low_stock").count(), 1)


class InventoryWebTests(TestCase):
    def test_owner_updates_stock_and_ownership_enforced(self):
        owner = make_user("o1@example.com", "owner")
        food = make_food(make_restaurant(owner))
        other_food = make_food(make_restaurant(make_user("o2@example.com", "owner"), name="Other"), name="Other food")
        self.client.force_login(owner)
        self.assertEqual(self.client.get(reverse("inventory:manage")).status_code, 200)
        response = self.client.post(reverse("inventory:update", args=[food.inventory.pk]),
                                    {"quantity": 2, "minimum_stock": 5})
        self.assertEqual(response.status_code, 302)
        food.inventory.refresh_from_db()
        self.assertEqual((food.inventory.quantity, food.inventory.status), (2, "low_stock"))
        response = self.client.post(reverse("inventory:update", args=[other_food.inventory.pk]),
                                    {"quantity": 999, "minimum_stock": 1})
        self.assertEqual(response.status_code, 404)
        other_food.inventory.refresh_from_db()
        self.assertEqual(other_food.inventory.quantity, 10)

    def test_invalid_numbers_rejected(self):
        owner = make_user("o1@example.com", "owner")
        food = make_food(make_restaurant(owner))
        self.client.force_login(owner)
        self.client.post(reverse("inventory:update", args=[food.inventory.pk]), {"quantity": -5, "minimum_stock": 1})
        food.inventory.refresh_from_db()
        self.assertEqual(food.inventory.quantity, 10)


class InventoryAPITests(APITestCase):
    def setUp(self):
        self.owner = make_user("o1@example.com", "owner")
        self.other = make_user("o2@example.com", "owner")
        self.food = make_food(make_restaurant(self.owner), stock=10)
        self.other_food = make_food(make_restaurant(self.other, name="Other"), name="Other food", stock=10)

    def test_list_only_own_items(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(reverse("api-inventory-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([i["food_item"] for i in response.data["results"]], [self.food.pk])

    def test_put_updates_quantity_and_status(self):
        self.client.force_authenticate(self.owner)
        url = reverse("api-inventory-detail", args=[self.food.inventory.pk])
        response = self.client.put(url, {"food_item": self.food.pk, "quantity": 0, "minimum_stock": 5}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "out_of_stock")

    def test_post_sets_stock_for_own_food_only(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(reverse("api-inventory-list"),
                                    {"food_item": self.food.pk, "quantity": 40, "minimum_stock": 8}, format="json")
        self.assertEqual(response.status_code, 201)
        self.food.inventory.refresh_from_db()
        self.assertEqual(self.food.inventory.quantity, 40)
        response = self.client.post(reverse("api-inventory-list"),
                                    {"food_item": self.other_food.pk, "quantity": 40, "minimum_stock": 8}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_other_owner_cannot_update(self):
        self.client.force_authenticate(self.other)
        url = reverse("api-inventory-detail", args=[self.food.inventory.pk])
        self.assertEqual(self.client.patch(url, {"quantity": 1}, format="json").status_code, 404)

    def test_customer_forbidden(self):
        self.client.force_authenticate(make_user("c@example.com"))
        self.assertEqual(self.client.get(reverse("api-inventory-list")).status_code, 403)

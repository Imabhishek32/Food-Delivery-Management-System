from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from core.factories import make_food, make_restaurant, make_user

from .models import Restaurant

PAYLOAD = {
    "name": "Spice Hub", "phone": "9876543210", "address_line": "5 Park Road", "city": "Nashik",
    "state": "Maharashtra", "postal_code": "422001", "delivery_fee": "25.00", "min_order_amount": "100.00",
    "avg_delivery_minutes": 35,
}


class RestaurantAPITests(APITestCase):
    def setUp(self):
        self.owner = make_user("o1@example.com", "owner")
        self.other_owner = make_user("o2@example.com", "owner")
        self.customer = make_user("c@example.com", "customer")
        self.admin = make_user("a@example.com", "admin")

    def test_owner_creates_restaurant_pending_approval(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(reverse("api-restaurant-list"), PAYLOAD, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(Restaurant.objects.get().owner, self.owner)

    def test_owner_cannot_create_second_restaurant(self):
        make_restaurant(self.owner)
        self.client.force_authenticate(self.owner)
        response = self.client.post(reverse("api-restaurant-list"), PAYLOAD, format="json")
        self.assertEqual(response.status_code, 400)

    def test_customer_and_anonymous_cannot_create(self):
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.client.post(reverse("api-restaurant-list"), PAYLOAD, format="json").status_code, 403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.post(reverse("api-restaurant-list"), PAYLOAD, format="json").status_code, (401, 403))

    def test_public_list_only_shows_approved(self):
        make_restaurant(self.owner, name="Visible")
        make_restaurant(self.other_owner, name="Hidden", status="pending")
        response = self.client.get(reverse("api-restaurant-list"))
        self.assertEqual(response.status_code, 200)
        names = [r["name"] for r in response.data["results"]]
        self.assertEqual(names, ["Visible"])

    def test_owner_sees_own_pending_restaurant_but_not_others(self):
        mine = make_restaurant(self.owner, name="Mine", status="pending")
        make_restaurant(self.other_owner, name="Theirs", status="pending")
        self.client.force_authenticate(self.owner)
        names = [r["name"] for r in self.client.get(reverse("api-restaurant-list")).data["results"]]
        self.assertEqual(names, ["Mine"])
        self.assertEqual(self.client.get(reverse("api-restaurant-detail", args=[mine.pk])).status_code, 200)

    def test_owner_updates_own_restaurant_but_cannot_change_status(self):
        restaurant = make_restaurant(self.owner, status="pending")
        self.client.force_authenticate(self.owner)
        response = self.client.patch(reverse("api-restaurant-detail", args=[restaurant.pk]),
                                     {"name": "Renamed", "status": "approved"}, format="json")
        self.assertEqual(response.status_code, 200)
        restaurant.refresh_from_db()
        self.assertEqual(restaurant.name, "Renamed")
        self.assertEqual(restaurant.status, "pending")

    def test_other_owner_cannot_update_or_delete(self):
        restaurant = make_restaurant(self.owner)
        self.client.force_authenticate(self.other_owner)
        url = reverse("api-restaurant-detail", args=[restaurant.pk])
        self.assertEqual(self.client.put(url, PAYLOAD, format="json").status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.assertTrue(Restaurant.objects.filter(pk=restaurant.pk).exists())

    def test_owner_deletes_own_restaurant(self):
        restaurant = make_restaurant(self.owner)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.delete(reverse("api-restaurant-detail", args=[restaurant.pk])).status_code, 204)

    def test_admin_approves_and_rejects(self):
        restaurant = make_restaurant(self.owner, status="pending")
        self.client.force_authenticate(self.admin)
        response = self.client.post(reverse("api-restaurant-approve", args=[restaurant.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "approved")
        response = self.client.post(reverse("api-restaurant-reject", args=[restaurant.pk]))
        self.assertEqual(response.data["status"], "rejected")

    def test_owner_cannot_approve(self):
        restaurant = make_restaurant(self.owner, status="pending")
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(reverse("api-restaurant-approve", args=[restaurant.pk])).status_code, 403)

    def test_search_filter(self):
        make_restaurant(self.owner, name="Pizza Palace", cuisine="Italian")
        make_restaurant(self.other_owner, name="Burger Barn", cuisine="American")
        response = self.client.get(reverse("api-restaurant-list"), {"search": "pizza"})
        self.assertEqual(len(response.data["results"]), 1)


class RestaurantWebTests(TestCase):
    def setUp(self):
        self.owner = make_user("o@example.com", "owner")

    def test_owner_creates_restaurant_via_form(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("restaurants:profile"), {
            "name": "Web Kitchen", "phone": "9876543210", "address_line": "1 Road", "city": "Pune",
            "state": "MH", "postal_code": "411001", "delivery_fee": "20", "min_order_amount": "0",
            "avg_delivery_minutes": 30, "is_open": "on"})
        self.assertRedirects(response, reverse("dashboard:restaurant"), fetch_redirect_response=False)
        restaurant = Restaurant.objects.get(owner=self.owner)
        self.assertEqual(restaurant.status, "pending")
        self.assertEqual(restaurant.slug, "web-kitchen")

    def test_pages_render_and_hide_unapproved(self):
        approved = make_restaurant(self.owner, name="Open Place")
        make_food(approved)
        self.assertEqual(self.client.get(reverse("restaurants:list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("restaurants:detail", args=[approved.slug])).status_code, 200)
        pending = make_restaurant(make_user("o2@example.com", "owner"), name="Soon", status="pending")
        self.assertEqual(self.client.get(reverse("restaurants:detail", args=[pending.slug])).status_code, 404)

    def test_unique_slug_generation(self):
        first = make_restaurant(self.owner, name="Same Name")
        second = make_restaurant(make_user("o3@example.com", "owner"), name="Same Name")
        self.assertNotEqual(first.slug, second.slug)

from django.core import mail
from django.test import TestCase

from accounts.models import User
from notifications.services import send_registration_email


class NotificationTests(TestCase):
    def test_registration_email_is_sent(self):
        user = User.objects.create_user(email="mail@example.com", password="Pass12345!x", first_name="Mia")
        self.assertTrue(send_registration_email(user))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Welcome", mail.outbox[0].subject)

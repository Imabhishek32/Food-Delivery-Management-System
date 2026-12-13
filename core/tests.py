from django.test import SimpleTestCase

from core.utils import parse_decimal


class UtilsTests(SimpleTestCase):
    def test_parse_decimal(self):
        self.assertEqual(str(parse_decimal("10.5")), "10.5")
        self.assertIsNone(parse_decimal("abc"))
        self.assertIsNone(parse_decimal(None))

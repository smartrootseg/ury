from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe
from .checkout_loyalty import apply_checkout_points


class TestCheckoutLoyalty(TestCase):
    def setUp(self):
        self.doc = MagicMock(grand_total=20, rounded_total=20, conversion_rate=1)
        self.doc.precision.return_value = 2
        self.doc.is_rounded_total_disabled.return_value = False

    def test_checks_ledger_then_uses_native_validation(self):
        def validate():
            self.doc.loyalty_amount = self.doc.loyalty_points
        self.doc.validate_loyalty_transaction.side_effect = validate
        with patch("ury.ury.api.checkout_loyalty.checkout_rewards", return_value={"program": "Rewards", "available": 10}):
            apply_checkout_points(self.doc, 10)
            self.assertEqual(self.doc.loyalty_amount, 10)
            self.assertEqual(self.doc.loyalty_program, "Rewards")
            with self.assertRaises(frappe.ValidationError):
                apply_checkout_points(self.doc, 11)
        self.doc.validate_loyalty_transaction.assert_called_once()

    def test_removing_points_clears_saved_draft(self):
        apply_checkout_points(self.doc, 0)
        self.assertEqual((self.doc.redeem_loyalty_points, self.doc.loyalty_points, self.doc.loyalty_amount), (0, 0, 0))

    def test_rejects_fractional_negative_and_boolean_values(self):
        for invalid in (0.5, "2.5", -1, True):
            with self.subTest(value=invalid), self.assertRaises(frappe.ValidationError):
                apply_checkout_points(self.doc, invalid)

import unittest

from app.instruments import classify_asset_type, is_common_stock


class InstrumentClassificationTests(unittest.TestCase):
    def test_only_explicit_stock_code_is_common_stock(self):
        self.assertEqual(classify_asset_type(300), "common_stock")
        self.assertEqual(classify_asset_type("300"), "common_stock")
        self.assertTrue(is_common_stock(300))

    def test_known_non_stock_codes_are_excluded(self):
        self.assertEqual(classify_asset_type(301), "preemptive_right")
        self.assertEqual(classify_asset_type(302), "fund_unit")
        self.assertFalse(is_common_stock(301))
        self.assertFalse(is_common_stock(302))

    def test_missing_and_unknown_codes_are_not_guessed(self):
        for value in (None, "", "unknown", 999, True):
            with self.subTest(value=value):
                self.assertEqual(classify_asset_type(value),
                                 "unclassified" if value in (None, "", "unknown", True)
                                 else "other_instrument")
                self.assertFalse(is_common_stock(value))


if __name__ == "__main__":
    unittest.main()

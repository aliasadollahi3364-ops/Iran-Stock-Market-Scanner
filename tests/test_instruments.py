import unittest

from app.instruments import classify_asset_type, is_common_stock


class InstrumentClassificationTests(unittest.TestCase):
    def test_all_known_common_share_market_codes(self):
        for code in (300, 303, 309):
            with self.subTest(code=code):
                self.assertEqual(classify_asset_type(code), "common_stock")
                self.assertTrue(is_common_stock(code))

    def test_known_non_common_instruments_are_excluded(self):
        self.assertEqual(classify_asset_type(302), "fund_unit")
        for code in (301, 304):
            with self.subTest(code=code):
                self.assertEqual(classify_asset_type(code), "other_instrument")
                self.assertFalse(is_common_stock(code))

    def test_unverified_numeric_codes_remain_unclassified(self):
        for code in (305, 316, 999):
            with self.subTest(code=code):
                self.assertEqual(classify_asset_type(code), "unclassified")
                self.assertFalse(is_common_stock(code))

    def test_missing_and_malformed_codes_are_not_guessed(self):
        for value in (None, "", "unknown", True):
            with self.subTest(value=value):
                self.assertEqual(classify_asset_type(value), "unclassified")
                self.assertFalse(is_common_stock(value))


if __name__ == "__main__":
    unittest.main()

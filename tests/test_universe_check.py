import unittest
from unittest.mock import patch

from app import main


class UniverseCheckTests(unittest.TestCase):
    def test_counts_all_supported_common_share_markets_and_excludes_other_assets(self):
        rows = [
            {"symbol": "TSE", "name": "بورس", "asset_type_code": 300,
             "instrument_type": "common_stock", "last_price_rial": 1000, "volume": 10},
            {"symbol": "FARA", "name": "فرابورس", "asset_type_code": 303,
             "instrument_type": "common_stock", "last_price_rial": 1100, "volume": 20},
            {"symbol": "BASE", "name": "بازار پایه", "asset_type_code": 309,
             "instrument_type": "common_stock", "last_price_rial": 1200, "volume": 30},
            {"symbol": "FUND", "name": "صندوق", "asset_type_code": 302,
             "instrument_type": "fund_unit", "last_price_rial": 1300, "volume": 40},
            {"symbol": "UNKNOWN", "name": "نامشخص", "asset_type_code": None,
             "instrument_type": "unclassified", "last_price_rial": 1400, "volume": 50},
        ]
        with patch.object(main.settings, "tsetmc_enabled", True), patch.object(
            main.TsetmcProvider, "get_symbols", return_value=rows
        ):
            result = main.universe_check()

        self.assertEqual(result["counts"]["common_stock"], 3)
        self.assertEqual(result["counts"]["fund_unit"], 1)
        self.assertEqual(result["counts"]["unclassified"], 1)
        self.assertNotIn("preemptive_right", result["counts"])
        self.assertEqual(
            [item["asset_type_code"] for item in result["common_stock_sample"]],
            [300, 303, 309],
        )
        self.assertTrue(result["selection_ready"])
        self.assertIn("300, 303, and 309", result["note"])


if __name__ == "__main__":
    unittest.main()

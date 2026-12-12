import unittest
from unittest.mock import patch

from app import main


class WeeklyCheckEndpointTests(unittest.TestCase):
    def test_endpoint_returns_read_only_weekly_history(self):
        daily = {
            "symbol": "نماد",
            "name": "شرکت نمونه",
            "candles": [
                {"date": "2026-12-05", "open": 100, "high": 110, "low": 95,
                 "close": 105, "volume": 10, "trade_count": 1},
                {"date": "2026-12-06", "open": 105, "high": 115, "low": 100,
                 "close": 110, "volume": 20, "trade_count": 2},
            ],
        }
        with patch.object(main.settings, "tsetmc_enabled", True), patch.object(
            main.TsetmcProvider, "get_daily_candles", return_value=daily
        ):
            result = main.weekly_check("نماد", 520)

        self.assertEqual(result["weekly_candles_count"], 1)
        self.assertEqual(result["candles"][0]["week_start"], "2026-12-05")
        self.assertEqual(result["candles"][0]["close"], 110)
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])


if __name__ == "__main__":
    unittest.main()

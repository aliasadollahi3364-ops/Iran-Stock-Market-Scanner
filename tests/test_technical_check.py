import unittest
from unittest.mock import patch

from fastapi import HTTPException
from app import main


class TechnicalCheckEndpointTests(unittest.TestCase):
    def test_long_term_endpoint_scores_weekly_ohlcv_read_only(self):
        daily = {
            "symbol": "نماد",
            "name": "شرکت نمونه",
            "candles": [
                {"date": f"2026-{(index // 28) + 1:02d}-{(index % 28) + 1:02d}",
                 "open": 100 + index, "high": 102 + index,
                 "low": 99 + index, "close": 101 + index,
                 "volume": 1000, "trade_count": 10}
                for index in range(60)
            ],
        }
        with patch.object(main.settings, "tsetmc_enabled", True), patch.object(
            main.TsetmcProvider, "get_daily_candles", return_value=daily
        ):
            result = main.technical_check("نماد", "long_term")
        self.assertEqual(result["horizon"], "long_term")
        self.assertEqual(result["timeframe"], "weekly")
        self.assertEqual(result["technical_max_points"], 75)
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])

    def test_short_term_waits_for_real_15m_history(self):
        with self.assertRaises(HTTPException) as context:
            main.technical_check("نماد", "short_term")
        self.assertEqual(context.exception.status_code, 503)
        self.assertIn("15-minute", context.exception.detail)


if __name__ == "__main__":
    unittest.main()

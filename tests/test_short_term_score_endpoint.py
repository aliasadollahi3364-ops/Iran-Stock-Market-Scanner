import unittest
from unittest.mock import patch

from app import main


class ShortTermScoreEndpointTests(unittest.TestCase):
    def test_returns_full_short_term_score_from_provider_candles(self):
        market = {
            "symbol": "TEST",
            "name": "Test Co",
            "source": "TSETMC individual trades",
            "sessions_loaded": 20,
            "fifteen_minute": {
                "candles_count": 100,
                "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 100,
            },
            "one_hour": {
                "candles_count": 60,
                "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 60,
            },
            "four_hour": {
                "candles_count": 20,
                "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 20,
            },
        }
        four = {
            "atr14": 5,
            "bullish": {
                "status": "valid_bullish_order_block",
                "quality_score": 10,
                "zone_low": 98,
                "zone_high": 101,
            },
        }
        one = {
            "atr14": 2,
            "bullish": {
                "status": "valid_bullish_order_block",
                "quality_score": 8,
                "zone_low": 99,
                "zone_high": 102,
            },
        }
        with patch.object(main.settings, "tsetmc_enabled", True), \
             patch.object(main.TsetmcProvider, "get_short_term_timeframes", return_value=market), \
             patch.object(main, "analyze_multi_timeframe_order_blocks", side_effect=[four, one]), \
             patch.object(main, "analyze_15m_order_block_entry", return_value={"signal_ready": True}):
            result = main.short_term_score_check("TEST", 20)
        self.assertEqual(result["final_score"], 95)
        self.assertEqual(result["horizon"], "short_term")
        self.assertTrue(result["entry_ready"])
        self.assertEqual(result["candles"]["4h"], 20)
        self.assertFalse(result["trading_enabled"])
        self.assertEqual(result["signals_created"], 0)

    def test_invalid_session_count_is_rejected(self):
        from fastapi import HTTPException
        with patch.object(main.settings, "tsetmc_enabled", True):
            with self.assertRaises(HTTPException) as context:
                main.short_term_score_check("TEST", 5)
        self.assertEqual(context.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()

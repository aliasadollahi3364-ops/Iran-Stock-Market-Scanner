import unittest
from unittest.mock import patch

from fastapi import HTTPException
from app import main


class ShortTermEntryCheckTests(unittest.TestCase):
    def setUp(self):
        self.market = {
            "symbol": "TEST",
            "name": "Test Co",
            "source": "TSETMC individual trades",
            "sessions_loaded": 20,
            "fifteen_minute": {"candles_count": 250, "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 250},
            "one_hour": {"candles_count": 60, "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 60},
            "four_hour": {"candles_count": 20, "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 20},
        }
        self.four = {
            "status": "analyzed",
            "atr14": 5,
            "bullish": {"status": "valid_bullish_order_block", "zone_low": 98, "zone_high": 101},
            "bearish": {"status": "no_valid_bearish_order_block"},
        }
        self.one = {
            "status": "analyzed",
            "atr14": 2,
            "bullish": {"status": "valid_bullish_order_block", "zone_low": 99, "zone_high": 102},
            "bearish": {"status": "no_valid_bearish_order_block"},
        }

    def test_entry_ready_only_when_4h_1h_confluence_and_15m_confirm(self):
        with patch.object(main.settings, "tsetmc_enabled", True), \
             patch.object(main.TsetmcProvider, "get_short_term_timeframes", return_value=self.market), \
             patch.object(main, "analyze_multi_timeframe_order_blocks", side_effect=[self.four, self.one]), \
             patch.object(main, "analyze_15m_order_block_entry", return_value={
                 "status": "15m_order_block_reclaim_confirmed",
                 "signal_ready": True,
                 "signals_created": 0,
                 "trading_enabled": False,
             }):
            result = main._compute_short_term_entry_check("TEST", 20)
        self.assertTrue(result["entry_ready"])
        self.assertEqual(result["status"], "entry_ready")
        self.assertTrue(result["confluence"]["aligned"])
        self.assertEqual(result["timeframes"], ["4h", "1h", "15m"])
        self.assertFalse(result["trading_enabled"])
        self.assertEqual(result["signals_created"], 0)

    def test_does_not_check_15m_entry_without_4h_1h_confluence(self):
        unaligned = {
            "status": "analyzed",
            "atr14": 2,
            "bullish": {"status": "valid_bullish_order_block", "zone_low": 120, "zone_high": 123},
            "bearish": {"status": "no_valid_bearish_order_block"},
        }
        with patch.object(main.settings, "tsetmc_enabled", True), \
             patch.object(main.TsetmcProvider, "get_short_term_timeframes", return_value=self.market), \
             patch.object(main, "analyze_multi_timeframe_order_blocks", side_effect=[self.four, unaligned]), \
             patch.object(main, "analyze_15m_order_block_entry") as entry:
            result = main._compute_short_term_entry_check("TEST", 20)
        self.assertFalse(result["entry_ready"])
        self.assertEqual(result["confluence"]["status"], "4h_1h_OB_zones_not_aligned")
        entry.assert_not_called()

    def test_rejects_invalid_session_count(self):
        with patch.object(main.settings, "tsetmc_enabled", True):
            with self.assertRaises(HTTPException) as context:
                main.short_term_entry_check("TEST", 5)
        self.assertEqual(context.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()

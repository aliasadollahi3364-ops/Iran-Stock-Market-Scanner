import unittest
from unittest.mock import patch

from fastapi import HTTPException
from app import main


class LongTermEntryCheckTests(unittest.TestCase):
    def setUp(self):
        self.daily = {
            "symbol": "TEST",
            "name": "Test Co",
            "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 60,
        }

    def test_waits_for_daily_setup_before_fetching_intraday(self):
        with patch.object(main.settings, "tsetmc_enabled", True), \
             patch.object(main.TsetmcProvider, "get_daily_candles", return_value=self.daily), \
             patch.object(main, "analyze_daily_range_breakout", return_value={
                 "status": "breakout_confirmed_waiting_for_pullback",
                 "score": 0,
                 "signal_ready": False,
             }), \
             patch.object(main, "analyze_ohlcv", return_value={"order_block": {"status": "none"}}), \
             patch.object(main.TsetmcProvider, "get_intraday_history") as intraday:
            result = main.long_term_entry_check("TEST", 10)
        self.assertFalse(result["entry_ready"])
        self.assertEqual(result["status"], "waiting_for_D1_breakout_and_retest")
        intraday.assert_not_called()

    def test_confirms_entry_only_after_real_15m_retest(self):
        intraday_data = {
            "source": "TSETMC individual trades aggregated by session",
            "sessions_loaded": 8,
            "candles_count": 100,
            "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}] * 100,
        }
        with patch.object(main.settings, "tsetmc_enabled", True), \
             patch.object(main.TsetmcProvider, "get_daily_candles", return_value=self.daily), \
             patch.object(main, "analyze_daily_range_breakout", return_value={
                 "status": "buy_setup_confirmed",
                 "score": 20,
                 "signal_ready": True,
                 "range_high": 100,
                 "range_low": 90,
             }), \
             patch.object(main, "analyze_ohlcv", return_value={"order_block": {"status": "valid_bullish_order_block"}}), \
             patch.object(main.TsetmcProvider, "get_intraday_history", return_value=intraday_data), \
             patch.object(main, "analyze_15m_retest_confirmation", return_value={
                 "status": "15m_retest_confirmed",
                 "signal_ready": True,
                 "score": 10,
             }):
            result = main.long_term_entry_check("TEST", 10)
        self.assertTrue(result["entry_ready"])
        self.assertEqual(result["status"], "entry_ready")
        self.assertEqual(result["intraday_candles_count"], 100)
        self.assertFalse(result["trading_enabled"])
        self.assertEqual(result["signals_created"], 0)

    def test_rejects_invalid_session_count(self):
        with patch.object(main.settings, "tsetmc_enabled", True):
            with self.assertRaises(HTTPException) as context:
                main.long_term_entry_check("TEST", 2)
        self.assertEqual(context.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()

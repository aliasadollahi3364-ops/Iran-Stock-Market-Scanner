import unittest
from unittest.mock import patch

from fastapi import HTTPException
from app import main


class StockScoreEndpointTests(unittest.TestCase):
    def setUp(self):
        self.daily = {
            "symbol": "نماد",
            "name": "شرکت نمونه",
            "candles": [{"open": 100, "high": 102, "low": 99, "close": 101, "volume": 1000}],
        }
        self.history = {
            "symbol": "نماد",
            "name": "شرکت نمونه",
            "ins_code": "12345",
            "sessions_count": 5,
            "source": "TSETMC ClientType history",
            "history": [{"date": f"202612{day:02d}", "individual": {}} for day in range(1, 6)],
        }
        self.technical = {
            "status": "partial_technical_analysis",
            "technical_max_points": 75,
            "components": {
                "trend": 16,
                "breakout_pullback": 5,
                "relative_volume": 12,
                "rsi_confirmation": 7,
                "order_block": 8,
            },
        }
        self.flow = {
            "status": "analyzed",
            "real_money_flow_score": 12,
            "buyer_strength_score": 8,
        }

    def test_returns_integrated_score_from_validated_sources(self):
        with patch.object(main.settings, "tsetmc_enabled", True), \
             patch.object(main.TsetmcProvider, "get_daily_candles", return_value=self.daily), \
             patch.object(main.TsetmcProvider, "get_client_type_history_for_symbol", return_value=self.history), \
             patch.object(main, "build_weekly_candles", return_value=[{}] * 60), \
             patch.object(main, "analyze_ohlcv", return_value=self.technical), \
             patch.object(main, "analyze_daily_range_breakout", return_value={"status": "buy_setup_confirmed", "score": 20, "signal_ready": True}), \
             patch.object(main, "analyze_investor_flow", return_value=self.flow):
            result = main.stock_score_check("نماد", "long_term", 5)
        self.assertEqual(result["status"], "complete_score")
        self.assertEqual(result["final_score"], 83)
        self.assertTrue(result["daily_range"]["signal_ready"])
        self.assertFalse(result["ranking_enabled"])
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])

    def test_short_term_waits_for_validated_intraday_history(self):
        with self.assertRaises(HTTPException) as context:
            main.stock_score_check("نماد", "short_term", 20)
        self.assertEqual(context.exception.status_code, 503)

    def test_disabled_tsetmc_provider_is_not_used(self):
        with patch.object(main.settings, "tsetmc_enabled", False):
            with self.assertRaises(HTTPException) as context:
                main.stock_score_check("نماد")
        self.assertEqual(context.exception.status_code, 503)

    def test_invalid_flow_session_count_is_rejected(self):
        with patch.object(main.settings, "tsetmc_enabled", True):
            with self.assertRaises(HTTPException) as context:
                main.stock_score_check("نماد", "long_term", 4)
        self.assertEqual(context.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()

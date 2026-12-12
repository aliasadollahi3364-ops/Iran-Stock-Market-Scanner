import unittest

from app.technical_analysis import analyze_ohlcv


def make_candles(count=60, rising=True):
    rows = []
    for index in range(count):
        close = 100 + index if rising else 100 - index * 0.1
        rows.append({
            "date": f"2026-01-{(index % 28) + 1:02d}",
            "open": close - 0.5,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "volume": 1000 if index < count - 1 else 2500,
        })
    return rows


class TechnicalAnalysisTests(unittest.TestCase):
    def test_requires_at_least_fifty_valid_candles(self):
        result = analyze_ohlcv(make_candles(49))
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["technical_points"])
        self.assertFalse(result["trading_enabled"])

    def test_returns_transparent_partial_score_and_missing_inputs(self):
        result = analyze_ohlcv(make_candles(60))
        self.assertEqual(result["status"], "partial_technical_analysis")
        self.assertEqual(result["technical_max_points"], 75)
        self.assertIn("trend", result["components"])
        self.assertIn("real_money_flow", result["missing_components"])
        self.assertIn("buyer_strength", result["missing_components"])
        self.assertIn("order_block", result["components"])
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])
        self.assertGreaterEqual(result["technical_points"], 0)
        self.assertLessEqual(result["technical_points"], 75)

    def test_invalid_candles_are_not_scored(self):
        result = analyze_ohlcv([
            {"open": 100, "high": 90, "low": 95, "close": 105, "volume": 20}
        ] * 60)
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(result["candles_validated"], 0)

    def test_rsi_is_confirmation_component_not_hard_filter(self):
        result = analyze_ohlcv(make_candles(60))
        self.assertIn("rsi_confirmation", result["components"])
        self.assertTrue(any("RSI" in reason for reason in result["reasons"]))


    def test_detects_real_ohlcv_bullish_order_block(self):
        rows = [
            {
                "open": 100.0, "high": 101.0, "low": 99.0,
                "close": 100.2, "volume": 1000,
            }
            for _ in range(50)
        ]
        rows.append({
            "open": 100.8, "high": 101.0, "low": 99.5,
            "close": 100.2, "volume": 1000,
        })
        rows.append({
            "open": 100.5, "high": 105.5, "low": 100.0,
            "close": 105.0, "volume": 3000,
        })
        rows.extend([
            {
                "open": 100.6, "high": 101.0, "low": 100.0,
                "close": 100.5, "volume": 1100,
            }
            for _ in range(8)
        ])
        result = analyze_ohlcv(rows)
        self.assertEqual(result["order_block"]["status"], "valid_bullish_order_block")
        self.assertEqual(result["components"]["order_block"], 10)


if __name__ == "__main__":
    unittest.main()

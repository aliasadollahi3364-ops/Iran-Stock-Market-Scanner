import unittest

from app.technical_analysis import analyze_15m_retest_confirmation


def candles(last):
    return [
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000},
        {"open": 100.0, "high": 101.0, "low": 99.5, "close": 100.5, "volume": 1100},
        last,
    ]


class FifteenMinuteRetestTests(unittest.TestCase):
    def test_confirms_bullish_reclaim_and_previous_high_break(self):
        result = analyze_15m_retest_confirmation(
            candles({
                "open": 100.2, "high": 102.0, "low": 99.9,
                "close": 101.5, "volume": 1500,
            }),
            100.0,
        )
        self.assertEqual(result["status"], "15m_retest_confirmed")
        self.assertTrue(result["signal_ready"])
        self.assertEqual(result["score"], 10)
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])

    def test_waits_when_price_has_not_retested_level(self):
        result = analyze_15m_retest_confirmation(
            candles({
                "open": 102.0, "high": 103.0, "low": 101.0,
                "close": 102.5, "volume": 1500,
            }),
            100.0,
        )
        self.assertEqual(result["status"], "15m_waiting_for_retest")
        self.assertFalse(result["signal_ready"])

    def test_does_not_confirm_weak_reclaim(self):
        result = analyze_15m_retest_confirmation(
            candles({
                "open": 100.0, "high": 101.2, "low": 99.9,
                "close": 100.8, "volume": 1500,
            }),
            100.0,
        )
        self.assertEqual(result["status"], "15m_retest_not_confirmed")
        self.assertFalse(result["signal_ready"])

    def test_rejects_close_below_daily_level(self):
        result = analyze_15m_retest_confirmation(
            candles({
                "open": 100.0, "high": 100.5, "low": 98.0,
                "close": 99.0, "volume": 1500,
            }),
            100.0,
        )
        self.assertEqual(result["status"], "15m_level_lost_wait")
        self.assertFalse(result["signal_ready"])

    def test_requires_valid_level_and_minimum_candles(self):
        self.assertEqual(
            analyze_15m_retest_confirmation([], 100)["status"],
            "insufficient_data",
        )
        self.assertEqual(
            analyze_15m_retest_confirmation(candles({
                "open": 100, "high": 102, "low": 99, "close": 101, "volume": 100
            }), 0)["status"],
            "invalid_level",
        )


if __name__ == "__main__":
    unittest.main()

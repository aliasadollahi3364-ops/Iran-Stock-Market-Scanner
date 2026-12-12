import unittest

from app.technical_analysis import analyze_daily_range_breakout


def make_range_history():
    rows = [
        {"open": 100.0, "high": 102.0, "low": 98.0, "close": 100.0, "volume": 1000}
        for _ in range(50)
    ]
    rows.append({
        "open": 102.0, "high": 111.0, "low": 101.0,
        "close": 110.0, "volume": 2000,
    })
    rows.append({
        "open": 103.5, "high": 105.0, "low": 102.2,
        "close": 104.5, "volume": 1200,
    })
    return rows


class DailyRangeBreakoutTests(unittest.TestCase):
    def test_only_confirms_after_daily_breakout_and_bullish_retest(self):
        result = analyze_daily_range_breakout(make_range_history())
        self.assertEqual(result["status"], "buy_setup_confirmed")
        self.assertTrue(result["signal_ready"])
        self.assertEqual(result["score"], 20)
        self.assertGreater(result["range_high"], result["range_low"])
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])

    def test_waits_for_retest_after_confirmed_breakout(self):
        rows = make_range_history()[:-1]
        result = analyze_daily_range_breakout(rows)
        self.assertEqual(result["status"], "breakout_confirmed_waiting_for_pullback")
        self.assertFalse(result["signal_ready"])
        self.assertEqual(result["score"], 0)

    def test_invalidates_breakout_after_close_back_inside_range(self):
        rows = make_range_history()
        rows[-1] = {
            "open": 102.0, "high": 103.0, "low": 98.0,
            "close": 99.0, "volume": 1300,
        }
        result = analyze_daily_range_breakout(rows)
        self.assertEqual(result["status"], "breakout_invalidated")
        self.assertFalse(result["signal_ready"])

    def test_rejects_invalid_lookback(self):
        result = analyze_daily_range_breakout(make_range_history(), 5)
        self.assertEqual(result["status"], "invalid_lookback")
        self.assertIsNone(result["score"])

    def test_does_not_invent_setup_with_insufficient_history(self):
        result = analyze_daily_range_breakout(make_range_history()[:30])
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["score"])


if __name__ == "__main__":
    unittest.main()

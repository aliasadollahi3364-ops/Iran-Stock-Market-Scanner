import unittest

from app.timeframes import build_weekly_candles


class WeeklyAggregationTests(unittest.TestCase):
    def test_aggregates_saturday_to_friday_week(self):
        daily = [
            {"date": "2026-12-09", "open": 120, "high": 130, "low": 115,
             "close": 125, "volume": 40, "trade_count": 4},
            {"date": "2026-12-05", "open": 100, "high": 110, "low": 95,
             "close": 105, "volume": 10, "trade_count": 1},
            {"date": "2026-12-08", "open": 105, "high": 125, "low": 100,
             "close": 120, "volume": 30, "trade_count": 3},
            {"date": "2026-12-12", "open": 130, "high": 140, "low": 125,
             "close": 135, "volume": 50, "trade_count": 5},
        ]
        weekly = build_weekly_candles(daily)
        self.assertEqual(len(weekly), 2)
        first = weekly[0]
        self.assertEqual(first["week_start"], "2026-12-05")
        self.assertEqual(first["first_session"], "2026-12-05")
        self.assertEqual(first["last_session"], "2026-12-09")
        self.assertEqual(first["open"], 100)
        self.assertEqual(first["high"], 130)
        self.assertEqual(first["low"], 95)
        self.assertEqual(first["close"], 125)
        self.assertEqual(first["volume"], 80)
        self.assertEqual(first["trading_days"], 3)

    def test_does_not_invent_missing_sessions_and_skips_invalid_rows(self):
        daily = [
            {"date": "2026-12-05", "open": 100, "high": 90, "low": 95,
             "close": 105, "volume": 10},
            {"date": "2026-12-06", "open": 105, "high": 110, "low": 100,
             "close": 108, "volume": 20},
        ]
        weekly = build_weekly_candles(daily)
        self.assertEqual(len(weekly), 1)
        self.assertEqual(weekly[0]["trading_days"], 1)
        self.assertEqual(weekly[0]["volume"], 20)

    def test_empty_input_returns_empty(self):
        self.assertEqual(build_weekly_candles([]), [])


if __name__ == "__main__":
    unittest.main()

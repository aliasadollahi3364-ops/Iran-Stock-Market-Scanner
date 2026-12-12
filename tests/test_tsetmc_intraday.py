import unittest

from app.providers.tsetmc import TsetmcError, TsetmcProvider


class TsetmcIntradayTests(unittest.TestCase):
    def test_build_15m_candles_from_trade_rows(self):
        trades = [
            {"minutes_since_midnight": 9 * 60, "price_rial": 100, "volume": 10},
            {"minutes_since_midnight": 9 * 60 + 7, "price_rial": 110, "volume": 20},
            {"minutes_since_midnight": 9 * 60 + 14, "price_rial": 105, "volume": 5},
            {"minutes_since_midnight": 9 * 60 + 15, "price_rial": 120, "volume": 7},
        ]
        candles = TsetmcProvider.build_ohlcv(trades, 15)
        self.assertEqual(len(candles), 2)
        self.assertEqual(candles[0]["time"], "09:00")
        self.assertEqual(candles[0]["open"], 100.0)
        self.assertEqual(candles[0]["high"], 110.0)
        self.assertEqual(candles[0]["low"], 100.0)
        self.assertEqual(candles[0]["close"], 105.0)
        self.assertEqual(candles[0]["volume"], 35)
        self.assertEqual(candles[0]["trade_count"], 3)
        self.assertEqual(candles[1]["time"], "09:15")

    def test_unsupported_interval_is_rejected(self):
        with self.assertRaises(TsetmcError):
            TsetmcProvider.build_ohlcv([], 7)

    def test_empty_intervals_are_omitted(self):
        trades = [
            {"minutes_since_midnight": 540, "price_rial": 100, "volume": 1},
            {"minutes_since_midnight": 570, "price_rial": 105, "volume": 2},
        ]
        candles = TsetmcProvider.build_ohlcv(trades, 15)
        self.assertEqual([item["time"] for item in candles], ["09:00", "09:30"])


if __name__ == "__main__":
    unittest.main()

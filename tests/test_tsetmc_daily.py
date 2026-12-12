import unittest
from unittest.mock import patch

from app.providers.tsetmc import TsetmcError, TsetmcProvider


class TsetmcDailyHistoryTests(unittest.TestCase):
    def test_maps_and_sorts_real_daily_ohlcv_rows(self):
        rows = [
            {"dEven": 20261211, "priceFirst": 110, "priceMax": 120,
             "priceMin": 105, "pClosing": 115, "qTotTran5J": 5000,
             "zTotTran": 40},
            {"dEven": 20261210, "priceFirst": 100, "priceMax": 115,
             "priceMin": 95, "pClosing": 110, "qTotTran5J": 4000,
             "zTotTran": 30},
        ]
        with patch.object(TsetmcProvider, "_get_json",
                          return_value={"closingPriceDaily": rows}):
            candles = TsetmcProvider().get_daily_history("12345", 260)

        self.assertEqual([x["date"] for x in candles],
                         ["2026-12-10", "2026-12-11"])
        self.assertEqual(candles[0]["open"], 100)
        self.assertEqual(candles[0]["high"], 115)
        self.assertEqual(candles[0]["low"], 95)
        self.assertEqual(candles[0]["close"], 110)
        self.assertEqual(candles[0]["volume"], 4000)
        self.assertEqual(candles[0]["source"],
                         "TSETMC daily closing-price history")

    def test_skips_malformed_or_inconsistent_rows(self):
        rows = [
            {"dEven": 20261210, "priceFirst": 100, "priceMax": 90,
             "priceMin": 95, "pClosing": 110, "qTotTran5J": 100},
            {"dEven": "bad-date", "priceFirst": 100, "priceMax": 110,
             "priceMin": 90, "pClosing": 105, "qTotTran5J": 100},
        ]
        with patch.object(TsetmcProvider, "_get_json",
                          return_value={"closingPriceDaily": rows}):
            with self.assertRaises(TsetmcError):
                TsetmcProvider().get_daily_history("12345")

    def test_rejects_invalid_instrument_and_limit(self):
        provider = TsetmcProvider()
        with self.assertRaises(TsetmcError):
            provider.get_daily_history("not-a-code")
        with self.assertRaises(TsetmcError):
            provider.get_daily_history("12345", 0)
        with self.assertRaises(TsetmcError):
            provider.get_daily_history("12345", 1001)


if __name__ == "__main__":
    unittest.main()

import unittest
from unittest.mock import patch

from app.providers.tsetmc import TsetmcProvider


class TsetmcIntradayHistoryTests(unittest.TestCase):
    def test_builds_ordered_multi_session_candles_from_real_trade_rows(self):
        provider = TsetmcProvider()
        dates = ["20261201", "20261202", "20261203", "20261204"]
        daily = [
            {"date": value[:4] + "-" + value[4:6] + "-" + value[6:]}
            for value in dates
        ]
        trades_by_date = {}
        for date_index, date in enumerate(dates):
            trades = []
            for bucket in range(14):
                minute = 9 * 60 + bucket * 15
                price = 1000 + date_index * 100 + bucket
                trades.append({
                    "minutes_since_midnight": minute,
                    "price_rial": price,
                    "volume": 100 + bucket,
                })
                trades.append({
                    "minutes_since_midnight": minute + 5,
                    "price_rial": price + 2,
                    "volume": 50,
                })
            trades_by_date[date] = trades

        with patch.object(provider, "get_symbols", return_value=[{
            "symbol": "TEST", "name": "Test Co", "ins_code": "123",
            "instrument_type": "common_stock",
        }]), patch.object(provider, "get_daily_history", return_value=daily), \
             patch.object(provider, "get_intraday_trades", side_effect=lambda code, date: trades_by_date[date]):
            result = provider.get_intraday_history("TEST", sessions=4, interval_minutes=15)

        self.assertEqual(result["candles_count"], 56)
        self.assertEqual(result["sessions_loaded"], 4)
        self.assertEqual(result["first_date"], "20261201")
        self.assertEqual(result["last_date"], "20261204")
        self.assertEqual(result["candles"][0]["open"], 1000)
        self.assertEqual(result["candles"][0]["close"], 1002)
        self.assertEqual(result["candles"][0]["date"], "20261201")
        self.assertFalse(result["trades_received"] == 0)

    def test_fails_closed_when_less_than_fifty_real_candles_exist(self):
        provider = TsetmcProvider()
        dates = ["20261201", "20261202", "20261203"]
        daily = [{"date": value[:4] + "-" + value[4:6] + "-" + value[6:]} for value in dates]
        trades = [
            {"minutes_since_midnight": 540, "price_rial": 100, "volume": 1},
            {"minutes_since_midnight": 545, "price_rial": 101, "volume": 1},
        ]
        with patch.object(provider, "get_symbols", return_value=[{
            "symbol": "TEST", "name": "Test Co", "ins_code": "123",
            "instrument_type": "common_stock",
        }]), patch.object(provider, "get_daily_history", return_value=daily), \
             patch.object(provider, "get_intraday_trades", return_value=trades):
            with self.assertRaisesRegex(Exception, "at least 50"):
                provider.get_intraday_history("TEST", sessions=3, interval_minutes=15)


if __name__ == "__main__":
    unittest.main()

import unittest
from unittest.mock import patch

from app.providers.tsetmc import TsetmcProvider


class ShortTermTimeframeProviderTests(unittest.TestCase):
    def test_builds_real_15m_1h_and_session_anchored_4h_bars(self):
        provider = TsetmcProvider()
        dates = [f"202611{day:02d}" for day in range(1, 21)]
        daily = [{"date": f"{date[:4]}-{date[4:6]}-{date[6:]}"} for date in dates]
        trades_by_date = {}
        for day_index, date in enumerate(dates):
            trades = []
            for bucket in range(14):
                minute = 9 * 60 + bucket * 15
                price = 1000 + day_index * 10 + bucket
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

        with patch("app.storage.get_intraday_session_cache", return_value=None), \
             patch("app.storage.save_intraday_session_cache"), \
             patch.object(provider, "get_symbols", return_value=[{
            "symbol": "TEST", "name": "Test Co", "ins_code": "123",
            "instrument_type": "common_stock",
        }]), patch.object(provider, "get_daily_history", return_value=daily), \
             patch.object(provider, "get_intraday_trades", side_effect=lambda code, date: trades_by_date[date]):
            result = provider.get_short_term_timeframes("TEST", sessions=20)

        self.assertEqual(result["fifteen_minute"]["candles_count"], 280)
        self.assertEqual(result["one_hour"]["candles_count"], 60)
        self.assertEqual(result["four_hour"]["candles_count"], 20)
        self.assertEqual(result["four_hour"]["candles"][0]["time"], "09:00")
        self.assertEqual(result["four_hour"]["candles"][0]["date"], dates[0])
        self.assertEqual(result["four_hour"]["bar_definition"], "09:00-13:00 Tehran session-anchored four-hour bar")
        self.assertEqual(result["trades_received"], 560)

    def test_limits_concurrent_session_fetches_to_two(self):
        import threading
        import time

        provider = TsetmcProvider()
        dates = [f"202611{day:02d}" for day in range(1, 21)]
        daily = [{"date": f"{date[:4]}-{date[4:6]}-{date[6:]}"} for date in dates]
        trades = []
        for bucket in range(14):
            minute = 9 * 60 + bucket * 15
            trades.extend([
                {"minutes_since_midnight": minute, "price_rial": 1000 + bucket, "volume": 10},
                {"minutes_since_midnight": minute + 5, "price_rial": 1001 + bucket, "volume": 10},
            ])

        lock = threading.Lock()
        active = 0
        peak_active = 0

        def fetch_session(code, date):
            nonlocal active, peak_active
            with lock:
                active += 1
                peak_active = max(peak_active, active)
            time.sleep(0.01)
            with lock:
                active -= 1
            return trades

        with patch("app.storage.get_intraday_session_cache", return_value=None), \
             patch("app.storage.save_intraday_session_cache"), \
             patch.object(provider, "get_symbols", return_value=[{
            "symbol": "TEST", "name": "Test Co", "ins_code": "123",
            "instrument_type": "common_stock",
        }]), patch.object(provider, "get_daily_history", return_value=daily), \
             patch.object(provider, "get_intraday_trades", side_effect=fetch_session):
            result = provider.get_short_term_timeframes("TEST", sessions=20)

        self.assertLessEqual(peak_active, 2)
        self.assertEqual(result["trades_received"], 560)
        self.assertEqual(result["four_hour"]["candles_count"], 20)

    def test_fails_closed_when_intraday_candle_history_is_insufficient(self):
        provider = TsetmcProvider()
        dates = [f"202611{day:02d}" for day in range(1, 11)]
        daily = [{"date": f"{date[:4]}-{date[4:6]}-{date[6:]}"} for date in dates]
        trades = [
            {"minutes_since_midnight": 540, "price_rial": 100, "volume": 10},
            {"minutes_since_midnight": 545, "price_rial": 101, "volume": 10},
        ]
        with patch("app.storage.get_intraday_session_cache", return_value=None), \
             patch("app.storage.save_intraday_session_cache"), \
             patch.object(provider, "get_symbols", return_value=[{
            "symbol": "TEST", "name": "Test Co", "ins_code": "123",
            "instrument_type": "common_stock",
        }]), patch.object(provider, "get_daily_history", return_value=daily), \
             patch.object(provider, "get_intraday_trades", return_value=trades):
            with self.assertRaisesRegex(Exception, "completed real 15m candles"):
                provider.get_short_term_timeframes("TEST", sessions=10)


if __name__ == "__main__":
    unittest.main()

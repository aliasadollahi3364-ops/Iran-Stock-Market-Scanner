import unittest
from unittest.mock import patch

from app import main


class DailyCheckEndpointTests(unittest.TestCase):
    def test_endpoint_returns_read_only_daily_history(self):
        expected = {
            "status": "connected",
            "source": "TSETMC daily closing-price history",
            "symbol": "نماد",
            "name": "شرکت نمونه",
            "ins_code": "12345",
            "candles_count": 2,
            "first_date": "2026-12-10",
            "last_date": "2026-12-11",
            "candles": [{"date": "2026-12-10"}, {"date": "2026-12-11"}],
            "signals_created": 0,
            "trading_enabled": False,
        }
        with patch.object(main.settings, "tsetmc_enabled", True), patch.object(
            main.TsetmcProvider, "get_daily_candles", return_value=expected
        ) as mocked:
            result = main.daily_check("نماد", 260)

        self.assertEqual(result, expected)
        mocked.assert_called_once_with(symbol="نماد", limit=260)
        self.assertFalse(result["trading_enabled"])
        self.assertEqual(result["signals_created"], 0)


if __name__ == "__main__":
    unittest.main()

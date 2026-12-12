import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from app.selection_scheduler import (
    is_tsetmc_trading_session,
    seconds_until_next_quarter,
    run_selection_tick,
)

TEHRAN = ZoneInfo("Asia/Tehran")


class SelectionSchedulerTests(unittest.TestCase):
    def test_session_window_uses_tehran_time_and_friday_is_closed(self):
        self.assertTrue(is_tsetmc_trading_session(datetime(2026, 12, 12, 9, 0, tzinfo=TEHRAN)))  # Saturday
        self.assertTrue(is_tsetmc_trading_session(datetime(2026, 12, 13, 12, 30, tzinfo=TEHRAN)))  # Sunday
        self.assertFalse(is_tsetmc_trading_session(datetime(2026, 12, 13, 12, 31, tzinfo=TEHRAN)))
        self.assertFalse(is_tsetmc_trading_session(datetime(2026, 12, 11, 10, 0, tzinfo=TEHRAN)))  # Friday

    def test_quarter_alignment_waits_for_next_15_minute_boundary(self):
        now = datetime(2026, 12, 13, 9, 7, 30, tzinfo=TEHRAN)
        self.assertEqual(seconds_until_next_quarter(now), 450.0)

    def test_exact_boundary_does_not_return_zero(self):
        now = datetime(2026, 12, 13, 9, 15, 0, tzinfo=TEHRAN)
        self.assertEqual(seconds_until_next_quarter(now), 900.0)


    @patch("app.selection_scheduler.get_settings")
    def test_live_data_switch_blocks_automatic_provider_calls(self, get_settings):
        get_settings.return_value = SimpleNamespace(
            tsetmc_enabled=True,
            live_data_enabled=False,
        )
        result = run_selection_tick()
        self.assertEqual(result["status"], "disabled")
        self.assertEqual(result["reason"], "LIVE_DATA_ENABLED is false")


if __name__ == "__main__":
    unittest.main()

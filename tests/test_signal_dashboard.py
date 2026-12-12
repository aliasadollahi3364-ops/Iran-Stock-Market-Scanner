import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import storage


class SignalDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "dashboard.db")
        self.settings_patch = patch.object(
            storage, "get_settings",
            return_value=SimpleNamespace(database_path=self.db_path),
        )
        self.settings_patch.start()
        storage.initialize()

    def tearDown(self):
        self.settings_patch.stop()
        self.temp_dir.cleanup()

    def add_signal(self):
        with storage.connect() as connection:
            connection.execute(
                """
                INSERT INTO signals
                    (symbol, name, side, entry_price_rial, stop_loss_rial,
                     target1_rial, target2_rial, target3_rial)
                VALUES (?, ?, 'buy', 10000, 9500, 10500, 11000, 12000)
                """,
                ("TEST", "نماد آزمایشی"),
            )

    def test_watchlist_add_and_list(self):
        saved = storage.add_watchlist_symbol("test", "نماد آزمایشی", 82)
        self.assertEqual(saved["status"], "saved")
        items = storage.get_watchlist()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["symbol"], "TEST")
        self.assertEqual(items[0]["score"], 82)

    def test_target_milestones_are_reported_only_once(self):
        self.add_signal()
        first = storage.evaluate_open_signals("TEST", 10600)
        second = storage.evaluate_open_signals("TEST", 10600)
        self.assertEqual([event["event"] for event in first], ["target1"])
        self.assertEqual(second, [])
        open_items = storage.get_open_signals()
        self.assertEqual(open_items[0]["target1_hit"], 1)

    def test_third_target_closes_signal_and_reports_all_crossed_targets(self):
        self.add_signal()
        events = storage.evaluate_open_signals("TEST", 12100)
        self.assertEqual(
            [event["event"] for event in events],
            ["target1", "target2", "target3"],
        )
        self.assertEqual(storage.get_open_signals(), [])

    def test_stop_loss_closes_signal(self):
        self.add_signal()
        events = storage.evaluate_open_signals("TEST", 9400)
        self.assertEqual([event["event"] for event in events], ["stop_loss"])
        self.assertEqual(storage.get_open_signals(), [])


if __name__ == "__main__":
    unittest.main()

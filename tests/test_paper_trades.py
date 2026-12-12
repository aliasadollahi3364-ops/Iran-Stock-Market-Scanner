import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import storage


class PaperTradeTrancheTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test.db")
        self.settings_patch = patch.object(
            storage, "get_settings", return_value=SimpleNamespace(database_path=self.db_path)
        )
        self.settings_patch.start()
        storage.initialize()

    def tearDown(self):
        self.settings_patch.stop()
        self.temp_dir.cleanup()

    def trade(self, *, side="buy", quantity=100, price_rial=10000, tranche=1):
        return storage.execute_paper_trade(
            symbol="TEST",
            name="نماد آزمایشی",
            side=side,
            quantity=quantity,
            price_rial=price_rial,
            horizon="long_term",
            tranche=tranche,
        )

    def test_first_and_second_tranches_are_accepted_in_order(self):
        first = self.trade(tranche=1)
        second = self.trade(tranche=2)
        self.assertEqual(first["status"], "recorded")
        self.assertEqual(second["status"], "recorded")
        account = storage.get_demo_account()
        self.assertEqual(account["positions"][0]["quantity"], 200)

    def test_second_tranche_without_first_is_rejected(self):
        with self.assertRaises(storage.PaperTradeError):
            self.trade(tranche=2)
        account = storage.get_demo_account()
        self.assertEqual(account["cash_balance_toman"], 20_000_000)
        self.assertEqual(account["positions"], [])

    def test_duplicate_first_tranche_is_rejected(self):
        self.trade(tranche=1)
        with self.assertRaises(storage.PaperTradeError):
            self.trade(tranche=1)
        self.assertEqual(len(storage.get_demo_account()["recent_transactions"]), 1)

    def test_duplicate_second_tranche_is_rejected(self):
        self.trade(tranche=1)
        self.trade(tranche=2)
        with self.assertRaises(storage.PaperTradeError):
            self.trade(tranche=2)
        self.assertEqual(len(storage.get_demo_account()["recent_transactions"]), 2)

    def test_position_cost_cap_is_enforced_across_both_tranches(self):
        self.trade(quantity=1000, price_rial=40000, tranche=1)  # 4,000,000 toman
        with self.assertRaises(storage.PaperTradeError):
            self.trade(quantity=1, price_rial=10000, tranche=2)
        account = storage.get_demo_account()
        self.assertEqual(account["positions"][0]["quantity"], 1000)
        self.assertEqual(account["cash_balance_toman"], 16_000_000)

    def test_full_sale_resets_tranche_history_for_a_new_position(self):
        self.trade(tranche=1)
        self.trade(side="sell", quantity=100, price_rial=10000, tranche=None)
        reopened = self.trade(tranche=1)
        self.assertEqual(reopened["status"], "recorded")
        self.assertEqual(storage.get_demo_account()["positions"][0]["quantity"], 100)


if __name__ == "__main__":
    unittest.main()

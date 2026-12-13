import unittest
from unittest.mock import patch

from app.notifier import _format_watchlist


class TelegramWatchlistTests(unittest.TestCase):
    @patch("app.selection_queue.get_selection_cycle")
    @patch("app.storage.get_watchlist")
    def test_watchlist_shows_only_validated_automatic_rankings_and_manual_list(
        self, get_watchlist, get_cycle
    ):
        get_watchlist.return_value = [{
            "symbol": "فولاد",
            "name": "فولاد مبارکه",
            "score": 70,
            "status": "monitor",
        }]
        get_cycle.return_value = {
            "status": "complete",
            "completed_candidates": 2,
            "total_candidates": 2,
            "items": [
                {
                    "symbol": "وبملت",
                    "result": {
                        "symbol": "وبملت",
                        "name": "بانک ملت",
                        "data_validated": True,
                        "horizon_scores": [
                            {
                                "status": "complete_score",
                                "horizon": "short_term",
                                "score": 86,
                                "reasons": ["تأیید واقعی"],
                            },
                            {
                                "status": "complete_score",
                                "horizon": "long_term",
                                "score": 78,
                                "reasons": ["داده کامل"],
                            },
                        ],
                    },
                },
                {
                    "symbol": "خودرو",
                    "result": {
                        "symbol": "خودرو",
                        "name": "ایران خودرو",
                        "data_validated": False,
                        "horizon_scores": [{
                            "status": "complete_score",
                            "horizon": "short_term",
                            "score": 99,
                            "reasons": ["نباید نمایش داده شود"],
                        }],
                    },
                },
            ],
        }

        message = _format_watchlist()

        self.assertIn("وبملت", message)
        self.assertIn("کوتاه‌مدت 86", message)
        self.assertIn("بلندمدت 78", message)
        self.assertIn("فولاد", message)
        self.assertNotIn("خودرو", message)

    @patch("app.selection_queue.get_selection_cycle")
    @patch("app.storage.get_watchlist")
    def test_watchlist_explains_pending_auto_selection_without_fabricating_stocks(
        self, get_watchlist, get_cycle
    ):
        get_watchlist.return_value = []
        get_cycle.return_value = {
            "status": "running",
            "completed_candidates": 3,
            "total_candidates": 50,
            "items": [],
        }

        message = _format_watchlist()

        self.assertIn("3 از 50", message)
        self.assertIn("هنوز امتیاز نهایی معتبر ثبت نشده", message)
        self.assertNotIn("وبملت", message)


if __name__ == "__main__":
    unittest.main()

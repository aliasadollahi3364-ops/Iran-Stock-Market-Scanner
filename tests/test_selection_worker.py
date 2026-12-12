import unittest
from unittest.mock import patch

from app.selection_worker import process_selection_batch


class FakeProvider:
    pass


class SelectionWorkerTests(unittest.TestCase):
    @patch("app.selection_worker.finish_selection_candidate")
    @patch("app.selection_worker.claim_selection_batch")
    @patch("app.selection_worker.initialize_selection_queue")
    @patch("app.selection_worker._long_term_score")
    @patch("app.selection_worker._short_term_score")
    def test_processes_one_candidate_and_persists_only_complete_horizons(
        self, short_score, long_score, initialize, claim, finish
    ):
        claim.return_value = {
            "status": "claimed",
            "generation": 7,
            "items": [{
                "symbol": "AAA",
                "name": "Alpha",
                "ins_code": "12345",
                "traded_value_rial": 1000,
            }],
        }
        short_score.return_value = {
            "status": "complete_score",
            "horizon": "short_term",
            "score": 81,
            "reasons": ["تأیید واقعی"],
            "data_validated": True,
        }
        long_score.return_value = {
            "status": "insufficient_data",
            "reason": "flow history unavailable",
        }
        finish.return_value = {"status": "complete"}

        result = process_selection_batch(provider=FakeProvider())

        initialize.assert_called_once()
        claim.assert_called_once_with(batch_size=1)
        short_score.assert_called_once()
        long_score.assert_called_once()
        finish.assert_called_once()
        stored = finish.call_args.kwargs["result"]
        self.assertEqual(stored["status"], "complete")
        self.assertTrue(stored["data_validated"])
        self.assertEqual(
            [row["horizon"] for row in stored["horizon_scores"]],
            ["short_term"],
        )
        self.assertEqual(result["processed"][0]["completed_horizons"], ["short_term"])
        self.assertFalse(result["trading_enabled"])
        self.assertEqual(result["signals_created"], 0)

    @patch("app.selection_worker.finish_selection_candidate")
    @patch("app.selection_worker.claim_selection_batch")
    @patch("app.selection_worker.initialize_selection_queue")
    @patch("app.selection_worker._long_term_score")
    @patch("app.selection_worker._short_term_score")
    def test_marks_candidate_failed_when_both_horizons_are_incomplete(
        self, short_score, long_score, initialize, claim, finish
    ):
        claim.return_value = {
            "status": "claimed",
            "generation": 8,
            "items": [{"symbol": "BBB", "name": "Beta", "ins_code": "12346"}],
        }
        short_score.return_value = {"status": "insufficient_data", "reason": "no OB"}
        long_score.return_value = {"status": "insufficient_data", "reason": "no flow"}
        finish.return_value = {"status": "failed"}

        result = process_selection_batch(provider=FakeProvider())

        self.assertIsNone(finish.call_args.kwargs["result"])
        self.assertIn("short_term", finish.call_args.kwargs["error"])
        self.assertIn("long_term", finish.call_args.kwargs["error"])
        self.assertEqual(result["processed"][0]["completed_horizons"], [])

    def test_batch_size_is_capped_at_two(self):
        with self.assertRaises(ValueError):
            process_selection_batch(batch_size=3)


if __name__ == "__main__":
    unittest.main()

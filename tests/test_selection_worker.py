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


    @patch("app.selection_worker.score_short_term_setup")
    @patch("app.selection_worker.analyze_15m_order_block_entry")
    @patch("app.selection_worker.analyze_multi_timeframe_order_blocks")
    def test_short_term_analysis_requests_twenty_sessions_for_one_hour_history(
        self, analyze_ob, analyze_entry, score_setup
    ):
        from app.selection_worker import _short_term_score

        class SessionAwareProvider:
            requested_sessions = None

            def get_short_term_timeframes(self, symbol, sessions):
                self.requested_sessions = sessions
                return {
                    "source": "TSETMC individual trades",
                    "sessions_loaded": 20,
                    "four_hour": {"candles": [{"close": 100}], "candles_count": 20},
                    "one_hour": {"candles": [{"close": 100}], "candles_count": 60},
                    "fifteen_minute": {"candles": [{"close": 100}], "candles_count": 280},
                }

        bullish = {
            "status": "valid_bullish_order_block",
            "zone_low": 90,
            "zone_high": 100,
        }
        analyze_ob.side_effect = [
            {"bullish": bullish, "atr14": 5},
            {"bullish": bullish, "atr14": 3},
        ]
        analyze_entry.return_value = {"signal_ready": True}
        score_setup.return_value = {
            "status": "complete_score",
            "final_score": 90,
            "classification": "entry_confirmed",
            "reasons": ["تأیید آزمایشی"],
            "components": {},
            "entry_ready": True,
        }
        provider = SessionAwareProvider()

        result = _short_term_score(provider, "TEST")

        self.assertEqual(provider.requested_sessions, 20)
        self.assertEqual(result["status"], "complete_score")
        self.assertEqual(result["candles"]["1h"], 60)

    def test_batch_size_is_capped_at_two(self):
        with self.assertRaises(ValueError):
            process_selection_batch(batch_size=3)


if __name__ == "__main__":
    unittest.main()

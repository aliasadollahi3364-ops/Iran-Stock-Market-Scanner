import unittest

from app.selection import score_short_term_setup


class ShortTermScoreTests(unittest.TestCase):
    def setUp(self):
        self.four = {
            "atr14": 5,
            "bullish": {
                "status": "valid_bullish_order_block",
                "quality_score": 10,
                "zone_low": 98,
                "zone_high": 101,
            },
        }
        self.one = {
            "atr14": 2,
            "bullish": {
                "status": "valid_bullish_order_block",
                "quality_score": 8,
                "zone_low": 99,
                "zone_high": 102,
            },
        }

    def test_scores_aligned_order_blocks_and_15m_confirmation(self):
        result = score_short_term_setup(
            self.four, self.one, {"signal_ready": True}
        )
        self.assertEqual(result["final_score"], 95)
        self.assertTrue(result["entry_ready"])
        self.assertEqual(result["components"]["four_hour_one_hour_confluence"], 25)
        self.assertEqual(result["components"]["fifteen_minute_confirmation"], 25)
        self.assertFalse(result["trading_enabled"])

    def test_missing_bullish_order_block_means_no_score_not_zero(self):
        result = score_short_term_setup(
            self.four,
            {"bullish": {"status": "no_valid_bullish_order_block"}},
            None,
        )
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["final_score"])
        self.assertFalse(result["ranking_enabled"])

    def test_unaligned_zones_get_no_confluence_points(self):
        one = {
            "bullish": {
                "status": "valid_bullish_order_block",
                "quality_score": 8,
                "zone_low": 120,
                "zone_high": 123,
            }
        }
        result = score_short_term_setup(self.four, one, {"signal_ready": False})
        self.assertEqual(result["components"]["four_hour_one_hour_confluence"], 0)
        self.assertEqual(result["components"]["fifteen_minute_confirmation"], 0)
        self.assertFalse(result["entry_ready"])


if __name__ == "__main__":
    unittest.main()

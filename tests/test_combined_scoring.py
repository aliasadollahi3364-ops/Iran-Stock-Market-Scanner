import unittest

from app.scoring import combine_partial_scores


class CombinedPartialScoreTests(unittest.TestCase):
    def setUp(self):
        self.technical = {
            "status": "partial_technical_analysis",
            "components": {
                "trend": 16,
                "breakout_pullback": 20,
                "relative_volume": 12,
                "rsi_confirmation": 7,
            },
        }
        self.flow = {
            "status": "analyzed",
            "real_money_flow_score": 12,
            "buyer_strength_score": 8,
        }

    def test_combines_only_available_ninety_points(self):
        result = combine_partial_scores(self.technical, self.flow)
        self.assertEqual(result["status"], "partial_score_only")
        self.assertEqual(result["partial_points"], 75)
        self.assertEqual(result["maximum_available_points"], 90)
        self.assertIsNone(result["final_score"])
        self.assertFalse(result["ranking_enabled"])
        self.assertEqual(result["missing_components"], ["order_block"])
        self.assertFalse(result["trading_enabled"])

    def test_refuses_missing_flow_data(self):
        result = combine_partial_scores(self.technical, {"status": "insufficient_data"})
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["partial_points"])

    def test_refuses_out_of_range_components(self):
        bad = dict(self.technical)
        bad["components"] = dict(self.technical["components"], trend=21)
        result = combine_partial_scores(bad, self.flow)
        self.assertEqual(result["status"], "insufficient_data")

    def test_does_not_assign_order_block_points(self):
        result = combine_partial_scores(self.technical, self.flow)
        self.assertNotIn("order_block", result["components"])
        self.assertEqual(result["unavailable_points"], 10)


if __name__ == "__main__":
    unittest.main()

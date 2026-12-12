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
                "order_block": 8,
            },
        }
        self.flow = {
            "status": "analyzed",
            "real_money_flow_score": 12,
            "buyer_strength_score": 8,
        }

    def test_combines_validated_one_hundred_points(self):
        result = combine_partial_scores(self.technical, self.flow)
        self.assertEqual(result["status"], "complete_score")
        self.assertEqual(result["final_score"], 83)
        self.assertEqual(result["maximum_available_points"], 100)
        self.assertEqual(result["classification"], "watchlist_candidate")
        self.assertFalse(result["ranking_enabled"])
        self.assertEqual(result["missing_components"], [])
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

    def test_uses_validated_order_block_points(self):
        result = combine_partial_scores(self.technical, self.flow)
        self.assertEqual(result["components"]["order_block"], 8)
        self.assertEqual(result["final_score"], 83)


if __name__ == "__main__":
    unittest.main()

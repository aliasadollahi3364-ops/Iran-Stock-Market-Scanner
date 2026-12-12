import unittest

from app.selection import build_liquidity_candidate_pool


class LiquidityCandidatePoolTests(unittest.TestCase):
    def row(self, symbol, value, **overrides):
        result = {
            "symbol": symbol,
            "ins_code": "123456",
            "name": symbol + " Co",
            "instrument_type": "common_stock",
            "last_price_rial": 1000,
            "volume": 100,
            "traded_value_rial": value,
            "source": "TSETMC",
        }
        result.update(overrides)
        return result

    def test_returns_most_liquid_common_stocks_only(self):
        rows = [
            self.row("A", 100),
            self.row("B", 300),
            self.row("C", 200),
            self.row("FUND", 999, instrument_type="fund_unit"),
        ]
        result = build_liquidity_candidate_pool(rows, limit=2)
        self.assertEqual([x["symbol"] for x in result["candidates"]], ["B", "C"])
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["excluded"]["non_common_stock"], 1)
        self.assertFalse(result["final_selection_ready"])
        self.assertEqual(result["status"], "liquidity_prefilter_only")
        self.assertEqual(result["candidates"][0]["ins_code"], "123456")

    def test_rejects_missing_zero_and_nonfinite_market_values(self):
        rows = [
            self.row("ZERO", 0),
            self.row("NAN", float("nan")),
            self.row("NO_VOLUME", 100, volume=0),
            self.row("GOOD", 50),
        ]
        result = build_liquidity_candidate_pool(rows)
        self.assertEqual([x["symbol"] for x in result["candidates"]], ["GOOD"])
        self.assertEqual(result["excluded"]["invalid_market_data"], 3)

    def test_deduplicates_symbol_using_highest_traded_value(self):
        result = build_liquidity_candidate_pool([
            self.row("ABC", 100),
            self.row("ABC", 500, name="ABC Updated"),
        ])
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["candidates"][0]["traded_value_rial"], 500)

    def test_limit_is_never_above_fifty(self):
        with self.assertRaises(ValueError):
            build_liquidity_candidate_pool([self.row("A", 10)], limit=51)


if __name__ == "__main__":
    unittest.main()

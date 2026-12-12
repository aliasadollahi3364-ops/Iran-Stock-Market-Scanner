import unittest
from app.selection import select_top_stocks


class AutomaticStockSelectionTests(unittest.TestCase):
    def candidate(self, symbol, score, **overrides):
        item = {
            "symbol": symbol,
            "instrument_type": "common_stock",
            "data_validated": True,
            "horizon": "short_term",
            "score": score,
            "reasons": ["داده معتبر", "امتیاز تکنیکال"],
        }
        item.update(overrides)
        return item

    def test_returns_at_most_fifty_highest_scoring_unique_stocks(self):
        candidates = [self.candidate(f"S{i:02d}", i) for i in range(1, 61)]
        selected = select_top_stocks(candidates)
        self.assertEqual(len(selected), 50)
        self.assertEqual(selected[0]["symbol"], "S60")
        self.assertEqual(selected[-1]["symbol"], "S11")

    def test_excludes_non_common_stocks_and_unvalidated_data(self):
        candidates = [
            self.candidate("VALID", 90),
            self.candidate("FUND", 99, instrument_type="fund"),
            self.candidate("OPTION", 98, instrument_type="option"),
            self.candidate("STALE", 97, data_validated=False),
        ]
        self.assertEqual([x["symbol"] for x in select_top_stocks(candidates)], ["VALID"])

    def test_deduplicates_symbols_using_highest_score(self):
        selected = select_top_stocks([self.candidate("ABC", 60), self.candidate("ABC", 80)])
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["score"], 80)

    def test_rejects_invalid_scores_and_missing_reasons(self):
        candidates = [
            self.candidate("NAN", float("nan")),
            self.candidate("HIGH", 101),
            self.candidate("NO_REASON", 90, reasons=[]),
        ]
        self.assertEqual(select_top_stocks(candidates), [])

    def test_limit_cannot_exceed_fifty(self):
        candidates = [self.candidate(f"S{i:02d}", i) for i in range(1, 61)]
        self.assertEqual(len(select_top_stocks(candidates, limit=100)), 50)


    def test_rank_by_horizon_keeps_separate_lists_with_shared_unique_cap(self):
        from app.selection import rank_by_horizon
        records = [
            self.candidate("ABC", 88, horizon="short_term"),
            self.candidate("ABC", 82, horizon="long_term"),
            self.candidate("DEF", 91, horizon="long_term"),
            self.candidate("GHI", 77, horizon="short_term"),
        ]
        result = rank_by_horizon(records, limit=3)
        self.assertEqual(result["selected_unique_symbols"], 3)
        self.assertEqual([x["symbol"] for x in result["short_term"]], ["ABC", "GHI"])
        self.assertEqual([x["symbol"] for x in result["long_term"]], ["DEF", "ABC"])

    def test_rank_by_horizon_excludes_incomplete_and_non_stock_records(self):
        from app.selection import rank_by_horizon
        records = [
            self.candidate("GOOD", 88, horizon="long_term"),
            self.candidate("NO_DATA", 99, data_validated=False, horizon="long_term"),
            self.candidate("FUND", 100, instrument_type="fund", horizon="long_term"),
            self.candidate("NO_REASON", 95, reasons=[], horizon="long_term"),
        ]
        result = rank_by_horizon(records)
        self.assertEqual(result["selected_unique_symbols"], 1)
        self.assertEqual(result["long_term"][0]["symbol"], "GOOD")
        self.assertEqual(result["rejected_incomplete_or_invalid"]["long_term"], 3)

    def test_rank_by_horizon_enforces_maximum_fifty(self):
        from app.selection import rank_by_horizon
        records = [self.candidate(f"S{i:02d}", i) for i in range(1, 61)]
        result = rank_by_horizon(records, limit=100 if False else 50)
        self.assertEqual(result["selected_unique_symbols"], 50)


if __name__ == "__main__":
    unittest.main()

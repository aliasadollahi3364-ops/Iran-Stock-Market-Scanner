import unittest

from app.fundamentals import analyze_fundamentals


def sample(**updates):
    row = {
        'period_end': '2026-09-22',
        'revenue': 1000,
        'gross_profit': 300,
        'operating_profit': 180,
        'net_profit': 120,
        'total_assets': 2000,
        'total_liabilities': 800,
        'equity': 1200,
        'operating_cash_flow': 150,
        'source_url': 'https://www.codal.ir/Report/123',
        'currency': 'IRR',
        'unit': 'million_rial',
        'statement_basis': 'consolidated',
    }
    row.update(updates)
    return row


class FundamentalsTests(unittest.TestCase):
    def test_analyzes_valid_official_normalized_statement(self):
        result = analyze_fundamentals(sample())
        self.assertEqual(result['status'], 'analyzed')
        self.assertEqual(result['profitability']['net_margin'], 0.12)
        self.assertEqual(result['leverage']['debt_to_assets'], 0.4)
        self.assertEqual(result['score'], 100)
        self.assertFalse(result['trade_signal'])

    def test_rejects_non_official_source(self):
        result = analyze_fundamentals(sample(source_url='https://example.com/report'))
        self.assertEqual(result['status'], 'unverified_source')
        self.assertIsNone(result['score'])

    def test_rejects_balance_sheet_mismatch(self):
        result = analyze_fundamentals(sample(equity=500))
        self.assertEqual(result['status'], 'balance_sheet_mismatch')
        self.assertIsNone(result['score'])

    def test_missing_data_never_gets_a_score(self):
        row = sample()
        del row['operating_cash_flow']
        result = analyze_fundamentals(row)
        self.assertEqual(result['status'], 'insufficient_data')
        self.assertIsNone(result['score'])

    def test_comparison_requires_same_unit_and_basis(self):
        previous = sample(period_end='2025-09-22', revenue=800, net_profit=100)
        current = sample()
        current['unit'] = 'rial'
        result = analyze_fundamentals(current, previous)
        self.assertEqual(result['previous_period_status'], 'incomparable_currency_unit_or_basis')
        self.assertIsNone(result['growth'])

    def test_growth_is_calculated_only_for_comparable_periods(self):
        previous = sample(period_end='2025-09-22', revenue=800, net_profit=100)
        result = analyze_fundamentals(sample(), previous)
        self.assertEqual(result['growth']['revenue_growth'], 0.25)
        self.assertEqual(result['growth']['net_profit_growth'], 0.2)


if __name__ == '__main__':
    unittest.main()
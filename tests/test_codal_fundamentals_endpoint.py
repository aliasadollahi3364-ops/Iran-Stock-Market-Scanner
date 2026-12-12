import unittest
from unittest.mock import patch

from app import main
from fastapi import HTTPException


class CodalFundamentalsEndpointTests(unittest.TestCase):
    def test_client_supplied_values_cannot_claim_official_provenance(self):
        with self.assertRaises(HTTPException) as raised:
            main.fundamentals_analyze({'current': {'source_url': 'https://www.codal.ir/fake'}})
        self.assertEqual(raised.exception.status_code, 403)
    @patch('app.main.fetch_latest_normalized_statement')
    def test_missing_period_or_unit_never_gets_a_fundamental_score(self, fetch):
        fetch.return_value = {
            'status': 'statement_extracted',
            'symbol': 'فولاد',
            'financials': {
                'revenue': 100, 'gross_profit': 30, 'operating_profit': 20,
                'net_profit': 10, 'total_assets': 200, 'total_liabilities': 80,
                'equity': 120, 'operating_cash_flow': 15,
            },
            'period_end': None,
            'unit': 'unknown_from_report_html',
        }
        result = main.fundamentals_codal_check('فولاد')
        self.assertEqual(result['fundamentals_status'], 'insufficient_period_or_unit_metadata')
        self.assertIsNone(result['fundamentals_score'])
        self.assertFalse(result['trade_signal'])

    @patch('app.main.fetch_latest_normalized_statement')
    def test_incomplete_codal_statement_is_not_scored(self, fetch):
        fetch.return_value = {'status': 'statement_incomplete', 'missing_fields': ['net_profit']}
        result = main.fundamentals_codal_check('فولاد')
        self.assertIsNone(result['fundamentals_score'])
        self.assertFalse(result['trade_signal'])


if __name__ == '__main__':
    unittest.main()
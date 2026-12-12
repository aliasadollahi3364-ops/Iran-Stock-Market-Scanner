import unittest
from unittest.mock import patch

from app.notifier import _handle_telegram_command


class TelegramFundamentalsCommandTests(unittest.TestCase):
    @patch('app.codal_client.fetch_latest_normalized_statement')
    def test_fundamentals_command_displays_verified_statement_analysis(self, fetch):
        fetch.return_value = {
            'status': 'statement_extracted',
            'period_end': '2026-09-22',
            'financials': {
                'revenue': 1000, 'gross_profit': 300, 'operating_profit': 180,
                'net_profit': 120, 'total_assets': 2000, 'total_liabilities': 800,
                'equity': 1200, 'operating_cash_flow': 150,
            },
            'source_url': 'https://www.codal.ir/Reports/Decision.aspx?LetterSerial=abc',
            'currency': 'IRR', 'unit': 'million_rial', 'statement_basis': 'separate',
            'audited': True,
        }
        message = _handle_telegram_command('/fundamentals فولاد')
        self.assertIn('بررسی بنیادی فولاد', message)
        self.assertIn('امتیاز غربالگری بنیادی', message)
        self.assertIn('سیگنال خرید یا فروش نیست', message)

    @patch('app.codal_client.fetch_latest_normalized_statement')
    def test_incomplete_statement_does_not_show_score(self, fetch):
        fetch.return_value = {
            'status': 'statement_incomplete',
            'missing_fields': ['net_profit'],
        }
        message = _handle_telegram_command('/fundamentals فولاد')
        self.assertIn('امتیاز صادر نشد', message)
        self.assertNotIn('/100', message)


if __name__ == '__main__':
    unittest.main()
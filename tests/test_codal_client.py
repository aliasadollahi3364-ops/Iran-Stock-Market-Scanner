import unittest
from unittest.mock import Mock, patch

from app.codal_client import (
    CodalError, _extract_fields, _parse_amount, _jalali_to_gregorian, fetch_latest_normalized_statement,
    search_latest_statement,
)


class CodalClientTests(unittest.TestCase):
    def test_parses_persian_and_negative_amounts(self):
        self.assertEqual(_parse_amount('۱٬۲۳۴,۵۶۷'), 1234567.0)
        self.assertEqual(_parse_amount('(۱۲۳۴)'), -1234.0)
        self.assertIsNone(_parse_amount('—'))

    def test_converts_jalali_period_end(self):
        self.assertEqual(_jalali_to_gregorian('۱۴۰۵/۰۶/۳۱'), '2026-09-22')
    def test_extracts_only_recognized_statement_rows(self):
        html = '''<table>
        <tr><td>۱</td><td>درآمدهای عملیاتی</td><td>۱۰۰۰</td><td>۸۰۰</td></tr>
        <tr><td>سود ناخالص</td><td>۳۰۰</td><td>۲۰۰</td></tr>
        <tr><td>متن غیرمالی</td><td>۹۹۹۹</td></tr>
        </table>'''
        result = _extract_fields(html, 2)
        self.assertEqual(result['revenue'], 1000.0)
        self.assertEqual(result['gross_profit'], 300.0)
        self.assertNotIn('net_profit', result)

    @patch('app.codal_client._paced_get')
    def test_search_finds_latest_excel_statement(self, get):
        response = Mock()
        response.json.return_value = {
            'Letters': [{
                'Symbol': 'فولاد', 'CompanyName': 'فولاد مبارکه',
                'Title': 'صورت‌های مالی سالانه حسابرسی شده',
                'HasExcel': True, 'TracingNo': 123,
                'PublishDateTime': '2026-10-01',
                'Url': '/Reports/Decision.aspx?LetterSerial=abc%3D%3D',
            }]
        }
        get.return_value = response
        result = search_latest_statement('فولاد')
        self.assertEqual(result['status'], 'found')
        self.assertEqual(result['tracing_no'], '123')
        self.assertTrue(result['audited'])
        self.assertTrue(result['excel_base_url'].endswith('/abc%3D%3D'))

    @patch('app.codal_client._paced_get')
    def test_statement_with_missing_rows_never_returns_full_financials(self, get):
        search = Mock()
        search.json.return_value = {
            'Letters': [{
                'Symbol': 'فولاد', 'CompanyName': 'فولاد',
                'Title': 'صورت‌های مالی میان‌دوره‌ای', 'HasExcel': True,
                'TracingNo': 1, 'PublishDateTime': '2026-10-01',
                'Url': '/Reports/Decision.aspx?LetterSerial=abc',
            }]
        }
        sheet = Mock()
        sheet.headers = {'Content-Type': 'text/html'}
        sheet.text = '<table><tr><td>درآمدهای عملیاتی</td><td>۱۰۰</td></tr></table>'
        get.side_effect = [search, sheet, sheet, sheet]
        result = fetch_latest_normalized_statement('فولاد')
        self.assertEqual(result['status'], 'statement_incomplete')
        self.assertIn('total_assets', result['missing_fields'])
        self.assertNotIn('financials', result)

    @patch('app.codal_client.requests.get')
    def test_redirects_are_rejected(self, get):
        response = Mock(status_code=302)
        get.return_value = response
        from app.codal_client import _paced_get
        with self.assertRaises(CodalError):
            _paced_get('https://search.codal.ir/api/search/v2/q?Symbol=x')


if __name__ == '__main__':
    unittest.main()
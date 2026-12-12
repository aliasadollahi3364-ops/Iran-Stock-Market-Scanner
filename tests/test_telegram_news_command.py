import unittest
from unittest.mock import patch

from app.notifier import _format_news, _handle_telegram_command


class TelegramNewsCommandTests(unittest.TestCase):
    @patch('app.official_news.get_recent_official_news')
    def test_news_command_shows_source_and_tone(self, get_news):
        get_news.return_value = {'items': [{
            'title': 'افزایش فروش شرکت',
            'link': 'https://www.irna.ir/news/1',
            'analysis': {
                'source_label': 'media_report_not_official',
                'publisher': 'ایرنا',
                'source_status': 'media_report_not_official',
                'tone': 'positive_wording',
                'mentioned_watchlist_symbols': ['فولاد'],
                'event_categories': ['sales_and_revenue'],
            },
        }]}
        message = _handle_telegram_command('/news')
        self.assertIn('ایرنا', message)
        self.assertIn('گزارش رسانه‌ای؛ غیررسمی', message)
        self.assertIn('عبارات مثبت', message)
        self.assertIn('فولاد', message)
        self.assertIn('اطلاعیه رسمی نیست', message)

    @patch('app.official_news.get_recent_official_news')
    def test_explicit_media_rumor_is_highlighted(self, get_news):
        get_news.return_value = {'items': [{
            'title': 'شایعه درباره شرکت',
            'analysis': {
                'source_label': 'media_report_not_official',
                'source_status': 'unconfirmed_claim_reported_by_media',
                'tone': 'unclear',
            },
        }]}
        self.assertIn('ادعای تأییدنشده', _format_news())


if __name__ == '__main__':
    unittest.main()
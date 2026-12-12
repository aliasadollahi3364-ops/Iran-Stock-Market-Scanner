import unittest
from unittest.mock import patch, Mock
import requests

from app.official_news import _allowed_feed_url, parse_feed, fetch_official_feed, fetch_media_feed


class OfficialNewsTests(unittest.TestCase):
    def test_only_https_official_domains_are_accepted(self):
        self.assertTrue(_allowed_feed_url('https://www.codal.ir/feed'))
        self.assertTrue(_allowed_feed_url('https://tsetmc.com/feed'))
        self.assertFalse(_allowed_feed_url('http://codal.ir/feed'))
        self.assertFalse(_allowed_feed_url('https://codal.ir.attacker.example/feed'))
        self.assertFalse(_allowed_feed_url('https://example.com/feed'))

    def test_parses_rss_and_deduplicates_by_stable_item_id(self):
        xml = '''<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>افشای اطلاعات بااهمیت</title><description>متن اطلاعیه</description>
        <link>https://www.codal.ir/Report/123</link><pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate></item>
        </channel></rss>'''
        first = parse_feed(xml, 'codal', 'https://www.codal.ir/feed')
        second = parse_feed(xml, 'codal', 'https://www.codal.ir/feed')
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]['item_id'], second[0]['item_id'])
        self.assertEqual(first[0]['classification'], 'official_disclosure')
        self.assertIn('افشای اطلاعات', first[0]['title'])

    def test_parses_atom_link_and_supervisor_classification(self):
        xml = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>پیام ناظر</title><summary>توقف نماد</summary>
        <link href="https://www.tsetmc.com/message/1"/><updated>2026-12-12T10:00:00Z</updated>
        </entry></feed>'''
        item = parse_feed(xml, 'supervisor', 'https://www.tsetmc.com/feed')[0]
        self.assertEqual(item['classification'], 'official_supervisor_feed')
        self.assertEqual(item['link'], 'https://www.tsetmc.com/message/1')

    def test_media_feed_is_separately_classified_as_non_official(self):
        xml = '''<rss><channel><item><title>گزارش بازار</title><description>خبر اقتصادی</description>
        <link>https://www.irna.ir/news/123</link></item></channel></rss>'''
        item = parse_feed(xml, 'media_irna', 'https://www.irna.ir/rss/tp/20')[0]
        self.assertEqual(item['classification'], 'media_report_not_official')

    @patch('app.official_news.requests.get')
    def test_media_feed_host_must_match_named_source(self, get):
        with self.assertRaises(ValueError):
            fetch_media_feed('irna', 'https://evil.example/rss')
        get.assert_not_called()
    @patch('app.official_news.requests.get')
    def test_feed_fetch_requires_allowed_url_before_network(self, get):
        with self.assertRaises(ValueError):
            fetch_official_feed('codal', 'https://evil.example/feed')
        get.assert_not_called()

    @patch('app.official_news.requests.get')
    def test_feed_redirects_are_rejected(self, get):
        response = Mock(status_code=302)
        get.return_value = response
        with self.assertRaises(ValueError):
            fetch_official_feed('codal', 'https://www.codal.ir/feed')
    @patch('app.official_news.requests.get')
    def test_http_errors_are_propagated(self, get):
        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError('bad status')
        get.return_value = response
        with self.assertRaises(requests.HTTPError):
            fetch_official_feed('codal', 'https://www.codal.ir/feed')


if __name__ == '__main__':
    unittest.main()
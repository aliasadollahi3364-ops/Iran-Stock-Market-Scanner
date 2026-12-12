import unittest

from app.news_analysis import analyze_news_tone


class NewsToneAnalysisTests(unittest.TestCase):
    def test_positive_wording_is_not_a_trade_signal(self):
        result = analyze_news_tone({
            'source_type': 'codal',
            'title': 'افزایش نرخ فروش و افزایش سود خالص',
            'summary': 'اطلاعیه رسمی شرکت',
        })
        self.assertEqual(result['tone'], 'positive_wording')
        self.assertEqual(result['source_status'], 'published_by_official_source')
        self.assertFalse(result['trade_signal'])
        self.assertEqual(result['economic_impact'], 'unknown_requires_company_financial_context')

    def test_negative_wording_is_flagged(self):
        result = analyze_news_tone({
            'source_type': 'codal',
            'title': 'کاهش تولید و افزایش زیان شرکت',
            'summary': '',
        })
        self.assertEqual(result['tone'], 'negative_wording')
        self.assertGreaterEqual(len(result['negative_phrases']), 2)

    def test_mixed_wording_is_not_forced_into_one_direction(self):
        result = analyze_news_tone({
            'source_type': 'supervisor',
            'title': 'افزایش صادرات همراه با کاهش سود',
            'summary': '',
        })
        self.assertEqual(result['tone'], 'mixed')

    def test_trading_halt_is_context_dependent(self):
        result = analyze_news_tone({
            'source_type': 'supervisor',
            'title': 'توقف نماد جهت افشای اطلاعات',
            'summary': '',
        })
        self.assertEqual(result['tone'], 'neutral_or_context_dependent')

    def test_only_watchlist_tickers_are_reported_as_mentions(self):
        result = analyze_news_tone({
            'source_type': 'codal',
            'title': 'افزایش نرخ فروش فملی',
            'summary': '',
        }, ['فملی', 'خودرو'])
        self.assertEqual(result['mentioned_watchlist_symbols'], ['فملی'])

    def test_news_is_categorized_by_financial_topic_and_explicit_percent_only(self):
        result = analyze_news_tone({
            'source_type': 'codal',
            'title': 'افزایش ۲۰ درصدی فروش و رشد سود خالص',
            'summary': 'تولید شرکت نیز افزایش یافته است.',
        })
        self.assertIn('sales_and_revenue', result['event_categories'])
        self.assertIn('profitability', result['event_categories'])
        self.assertIn('production_and_operations', result['event_categories'])
        self.assertEqual(result['explicit_percentages'][0]['value_percent'], 20.0)
        self.assertEqual(result['explicit_percentages'][0]['interpretation'], 'explicit_number_only_direction_and_materiality_not_inferred')
    def test_media_reports_are_not_mislabeled_as_official(self):
        result = analyze_news_tone({
            'source_type': 'media_irna',
            'title': 'گزارش افزایش فروش شرکت',
            'summary': '',
        })
        self.assertEqual(result['source_label'], 'media_report_not_official')
        self.assertEqual(result['source_status'], 'media_report_not_official')
        self.assertFalse(result['trade_signal'])

    def test_explicit_rumor_wording_is_flagged_separately(self):
        result = analyze_news_tone({
            'source_type': 'media_mehr',
            'title': 'شایعه افزایش سود شرکت',
            'summary': '',
        })
        self.assertEqual(result['source_status'], 'unconfirmed_claim_reported_by_media')
    def test_unknown_source_is_not_claimed_official(self):
        result = analyze_news_tone({
            'source_type': 'social',
            'title': 'شایعه افزایش سود',
            'summary': '',
        })
        self.assertEqual(result['source_status'], 'unverified')


if __name__ == '__main__':
    unittest.main()
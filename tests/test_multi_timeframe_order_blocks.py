import unittest

from app.order_blocks import (
    analyze_multi_timeframe_order_blocks,
    analyze_15m_order_block_entry,
)


def bullish_ob_candles():
    rows = [
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 99.5, "volume": 1000}
        for _ in range(19)
    ]
    rows.append({
        "open": 100.0, "high": 101.0, "low": 98.5,
        "close": 99.0, "volume": 1100,
    })
    rows.append({
        "open": 99.5, "high": 111.0, "low": 99.0,
        "close": 110.0, "volume": 3000,
    })
    return rows


def bearish_ob_candles():
    rows = [
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1000}
        for _ in range(19)
    ]
    rows.append({
        "open": 99.0, "high": 101.5, "low": 98.5,
        "close": 101.0, "volume": 1100,
    })
    rows.append({
        "open": 100.5, "high": 101.0, "low": 89.0,
        "close": 90.0, "volume": 3000,
    })
    return rows


class MultiTimeframeOrderBlockTests(unittest.TestCase):
    def test_detects_bullish_order_block_from_real_ohlcv_shape(self):
        result = analyze_multi_timeframe_order_blocks(bullish_ob_candles())
        self.assertEqual(result["status"], "analyzed")
        self.assertEqual(result["bullish"]["status"], "valid_bullish_order_block")
        self.assertAlmostEqual(result["bullish"]["zone_low"], 98.5)
        self.assertAlmostEqual(result["bullish"]["zone_high"], 100.0)

    def test_detects_bearish_order_block_as_resistance_context(self):
        result = analyze_multi_timeframe_order_blocks(bearish_ob_candles())
        self.assertEqual(result["bearish"]["status"], "valid_bearish_order_block")
        self.assertAlmostEqual(result["bearish"]["zone_low"], 99.0)
        self.assertAlmostEqual(result["bearish"]["zone_high"], 101.5)

    def test_requires_minimum_twenty_valid_candles(self):
        result = analyze_multi_timeframe_order_blocks(bullish_ob_candles()[:19])
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["bullish"])

    def test_invalidated_bullish_zone_is_not_returned(self):
        rows = bullish_ob_candles()
        rows.append({
            "open": 99.0, "high": 99.5, "low": 96.0,
            "close": 97.0, "volume": 1500,
        })
        result = analyze_multi_timeframe_order_blocks(rows)
        self.assertEqual(result["bullish"]["status"], "no_valid_bullish_order_block")

    def test_15m_entry_requires_zone_touch_bullish_close_and_previous_high_break(self):
        rows = [
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000},
            {"open": 100.0, "high": 101.0, "low": 99.5, "close": 100.5, "volume": 1000},
            {"open": 100.2, "high": 102.0, "low": 99.8, "close": 101.5, "volume": 1500},
        ]
        result = analyze_15m_order_block_entry(rows, 99.5, 101.0)
        self.assertTrue(result["signal_ready"])
        self.assertEqual(result["status"], "15m_order_block_reclaim_confirmed")
        self.assertFalse(result["trading_enabled"])
        self.assertEqual(result["signals_created"], 0)

    def test_15m_entry_waits_if_price_does_not_touch_zone(self):
        rows = [
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000},
            {"open": 101.0, "high": 102.0, "low": 100.5, "close": 101.5, "volume": 1000},
            {"open": 102.0, "high": 103.0, "low": 101.5, "close": 102.5, "volume": 1500},
        ]
        result = analyze_15m_order_block_entry(rows, 99.5, 101.0)
        self.assertFalse(result["signal_ready"])
        self.assertEqual(result["status"], "15m_waiting_for_order_block_retest")


if __name__ == "__main__":
    unittest.main()

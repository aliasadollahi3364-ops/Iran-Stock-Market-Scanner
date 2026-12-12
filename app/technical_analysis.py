"""Transparent OHLCV-only technical analysis; not a complete stock score."""
from __future__ import annotations

from math import isfinite
from typing import Any


def _valid_candles(candles: list[dict[str, Any]]) -> list[dict[str, float]]:
    clean: list[dict[str, float]] = []
    for candle in candles:
        try:
            values = {
                "open": float(candle["open"]),
                "high": float(candle["high"]),
                "low": float(candle["low"]),
                "close": float(candle["close"]),
                "volume": float(candle["volume"]),
            }
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not all(isfinite(value) for value in values.values()):
            continue
        if min(values["open"], values["high"], values["low"], values["close"]) <= 0:
            continue
        if values["volume"] < 0 or values["low"] > values["high"]:
            continue
        if values["low"] > min(values["open"], values["close"]):
            continue
        if values["high"] < max(values["open"], values["close"]):
            continue
        clean.append(values)
    return clean


def _rsi(closes: list[float], period: int = 14) -> float:
    changes = [closes[index] - closes[index - 1] for index in range(1, len(closes))]
    if len(changes) < period:
        raise ValueError("Not enough closes for RSI")
    initial = changes[:period]
    average_gain = sum(max(change, 0.0) for change in initial) / period
    average_loss = sum(max(-change, 0.0) for change in initial) / period
    for change in changes[period:]:
        average_gain = (average_gain * (period - 1) + max(change, 0.0)) / period
        average_loss = (average_loss * (period - 1) + max(-change, 0.0)) / period
    if average_loss == 0:
        return 100.0 if average_gain > 0 else 50.0
    relative_strength = average_gain / average_loss
    return 100.0 - (100.0 / (1.0 + relative_strength))



def _order_block_analysis(rows: list[dict[str, float]]) -> dict[str, Any]:
    """Detect a conservative bullish OB from a bearish candle before displacement."""
    if len(rows) < 50:
        return {"score": None, "status": "insufficient_data"}
    true_ranges = []
    for index in range(1, len(rows)):
        current = rows[index]
        previous_close = rows[index - 1]["close"]
        true_ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close),
        ))
    atr = sum(true_ranges[-14:]) / 14 if len(true_ranges) >= 14 else 0.0
    if atr <= 0:
        return {"score": None, "status": "insufficient_data"}

    start = max(10, len(rows) - 20)
    selected = None
    for impulse_index in range(len(rows) - 1, start - 1, -1):
        impulse = rows[impulse_index]
        prior_high = max(row["high"] for row in rows[max(0, impulse_index - 10):impulse_index])
        if impulse["close"] - impulse["open"] < 1.2 * atr or impulse["close"] <= prior_high:
            continue
        origin_index = next(
            (index for index in range(impulse_index - 1, max(-1, impulse_index - 6), -1)
             if rows[index]["close"] < rows[index]["open"]),
            None,
        )
        if origin_index is None:
            continue
        origin = rows[origin_index]
        zone_low, zone_high = origin["low"], origin["open"]
        if zone_high <= zone_low:
            continue
        if any(row["close"] < zone_low for row in rows[origin_index + 1:]):
            continue
        selected = {
            "origin_index": origin_index,
            "impulse_index": impulse_index,
            "zone_low": zone_low,
            "zone_high": zone_high,
        }
        break

    if selected is None:
        return {"score": 0, "status": "no_valid_bullish_order_block", "atr14": round(atr, 4)}

    last_close = rows[-1]["close"]
    low, high = selected["zone_low"], selected["zone_high"]
    distance = max(0.0, low - last_close, last_close - high)
    if low <= last_close <= high:
        score, proximity = 10, "inside_zone"
    elif distance <= 0.5 * atr:
        score, proximity = 8, "near_zone"
    elif distance <= atr:
        score, proximity = 5, "approaching_zone"
    else:
        score, proximity = 0, "far_from_zone"
    return {
        "score": score,
        "status": "valid_bullish_order_block",
        "zone_low": round(low, 4),
        "zone_high": round(high, 4),
        "distance_from_zone": round(distance, 4),
        "atr14": round(atr, 4),
        "proximity": proximity,
        "origin_candle_index": selected["origin_index"],
        "impulse_candle_index": selected["impulse_index"],
    }


def analyze_daily_range_breakout(
    candles: list[dict[str, Any]],
    lookback: int = 20,
) -> dict[str, Any]:
    """Detect a daily range breakout followed by a confirmed retest.

    A signal-ready setup requires a prior daily close above range resistance,
    followed by a later daily candle that retests resistance and closes bullish
    back above it. This function never places orders or creates stored signals.
    """
    if isinstance(lookback, bool) or not isinstance(lookback, int) or not 10 <= lookback <= 60:
        return {"status": "invalid_lookback", "score": None, "signal_ready": False}
    rows = _valid_candles(candles if isinstance(candles, list) else [])
    minimum = max(lookback + 15, 50)
    if len(rows) < minimum:
        return {
            "status": "insufficient_data",
            "candles_validated": len(rows),
            "minimum_candles": minimum,
            "score": None,
            "signal_ready": False,
        }

    ranges = []
    for breakout_index in range(max(lookback + 14, len(rows) - 12), len(rows)):
        base = rows[breakout_index - lookback:breakout_index]
        if len(base) != lookback:
            continue
        resistance = max(row["high"] for row in base)
        support = min(row["low"] for row in base)
        true_ranges = []
        for index in range(max(1, breakout_index - 14), breakout_index):
            current = rows[index]
            previous_close = rows[index - 1]["close"]
            true_ranges.append(max(
                current["high"] - current["low"],
                abs(current["high"] - previous_close),
                abs(current["low"] - previous_close),
            ))
        atr = sum(true_ranges) / len(true_ranges) if true_ranges else 0.0
        if atr <= 0 or resistance - support > 6.0 * atr:
            continue
        breakout = rows[breakout_index]
        average_volume = sum(row["volume"] for row in base[-10:]) / min(10, len(base))
        if (
            breakout["close"] > resistance + 0.15 * atr
            and average_volume > 0
            and breakout["volume"] >= 1.1 * average_volume
        ):
            ranges.append({
                "breakout_index": breakout_index,
                "resistance": resistance,
                "support": support,
                "atr": atr,
            })

    if not ranges:
        return {
            "status": "no_valid_daily_range_breakout",
            "score": 0,
            "signal_ready": False,
            "lookback": lookback,
        }

    setup = ranges[-1]
    resistance = setup["resistance"]
    support = setup["support"]
    atr = setup["atr"]
    breakout_index = setup["breakout_index"]
    later = rows[breakout_index + 1:]
    if not later:
        return {
            "status": "breakout_confirmed_waiting_for_pullback",
            "score": 0,
            "signal_ready": False,
            "range_high": round(resistance, 4),
            "range_low": round(support, 4),
            "breakout_candle_index": breakout_index,
            "atr14": round(atr, 4),
        }

    if any(row["close"] < resistance - 0.5 * atr for row in later):
        return {
            "status": "breakout_invalidated",
            "score": 0,
            "signal_ready": False,
            "range_high": round(resistance, 4),
            "range_low": round(support, 4),
            "breakout_candle_index": breakout_index,
            "atr14": round(atr, 4),
        }

    last = rows[-1]
    retest = (
        last["low"] <= resistance + 0.3 * atr
        and last["low"] >= resistance - 0.5 * atr
        and last["close"] >= resistance
        and last["close"] > last["open"]
    )
    if retest:
        return {
            "status": "buy_setup_confirmed",
            "score": 20,
            "signal_ready": True,
            "range_high": round(resistance, 4),
            "range_low": round(support, 4),
            "breakout_candle_index": breakout_index,
            "retest_candle_index": len(rows) - 1,
            "atr14": round(atr, 4),
            "confirmation": "daily bullish retest close above former range resistance",
            "signals_created": 0,
            "trading_enabled": False,
        }

    return {
        "status": "breakout_confirmed_waiting_for_pullback",
        "score": 0,
        "signal_ready": False,
        "range_high": round(resistance, 4),
        "range_low": round(support, 4),
        "breakout_candle_index": breakout_index,
        "last_close": round(last["close"], 4),
        "atr14": round(atr, 4),
        "signals_created": 0,
        "trading_enabled": False,
    }



def analyze_15m_retest_confirmation(
    candles: list[dict[str, Any]],
    level: float,
) -> dict[str, Any]:
    """Confirm a 15m bullish reaction at a previously validated D1 breakout level."""
    rows = _valid_candles(candles if isinstance(candles, list) else [])
    try:
        price_level = float(level)
    except (TypeError, ValueError, OverflowError):
        price_level = 0.0
    if not isfinite(price_level) or price_level <= 0:
        return {"status": "invalid_level", "signal_ready": False, "score": None}
    if len(rows) < 3:
        return {
            "status": "insufficient_data",
            "candles_validated": len(rows),
            "minimum_candles": 3,
            "signal_ready": False,
            "score": None,
        }

    last = rows[-1]
    previous = rows[-2]
    tolerance = price_level * 0.0025
    touched_level = (
        last["low"] <= price_level + tolerance
        and last["low"] >= price_level - tolerance
    )
    bullish_reclaim = last["close"] > last["open"] and last["close"] >= price_level
    took_previous_high = last["close"] > previous["high"]

    if last["close"] < price_level - tolerance:
        status = "15m_level_lost_wait"
    elif touched_level and bullish_reclaim and took_previous_high:
        return {
            "status": "15m_retest_confirmed",
            "score": 10,
            "signal_ready": True,
            "reference_level": round(price_level, 4),
            "retest_low": round(last["low"], 4),
            "confirmation_close": round(last["close"], 4),
            "tolerance": round(tolerance, 4),
            "confirmation": "15m candle touched the D1 breakout level, closed bullish above it, and closed above the previous 15m high",
            "signals_created": 0,
            "trading_enabled": False,
        }
    elif last["low"] > price_level + tolerance:
        status = "15m_waiting_for_retest"
    else:
        status = "15m_retest_not_confirmed"

    return {
        "status": status,
        "score": 0,
        "signal_ready": False,
        "reference_level": round(price_level, 4),
        "last_low": round(last["low"], 4),
        "last_close": round(last["close"], 4),
        "tolerance": round(tolerance, 4),
        "signals_created": 0,
        "trading_enabled": False,
    }


def analyze_ohlcv(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """Score technical structure and a conservative OHLCV-derived bullish OB.

    Maximum is 75 points. Investor flow and buyer strength remain separate inputs.
    """
    rows = _valid_candles(candles if isinstance(candles, list) else [])
    if len(rows) < 50:
        return {
            "status": "insufficient_data",
            "candles_validated": len(rows),
            "minimum_candles": 50,
            "technical_points": None,
            "technical_max_points": 75,
            "technical_percent": None,
            "missing_components": [
                "real_money_flow",
                "buyer_strength",
            ],
            "signals_created": 0,
            "trading_enabled": False,
        }

    closes = [row["close"] for row in rows]
    volumes = [row["volume"] for row in rows]
    last_close = closes[-1]
    sma20 = sum(closes[-20:]) / 20
    sma50 = sum(closes[-50:]) / 50
    trend = 0
    if last_close > sma20:
        trend += 8
    if sma20 > sma50:
        trend += 8
    if closes[-1] > closes[-6]:
        trend += 4

    previous_window = rows[-21:-1]
    previous_high = max(row["high"] for row in previous_window)
    previous_low = min(row["low"] for row in previous_window)
    last = rows[-1]
    breakout = 0
    if last_close > previous_high:
        breakout = 20
    elif last["low"] <= previous_high * 1.015 and last_close >= previous_high * 0.985:
        breakout = 16
    elif last_close >= previous_high * 0.97:
        breakout = 10
    elif last_close > previous_low:
        breakout = 5

    average_volume = sum(volumes[-21:-1]) / 20
    relative_volume = (volumes[-1] / average_volume) if average_volume > 0 else 0.0
    if relative_volume >= 2.0:
        volume_points = 15
    elif relative_volume >= 1.5:
        volume_points = 12
    elif relative_volume >= 1.2:
        volume_points = 9
    elif relative_volume >= 0.8:
        volume_points = 5
    else:
        volume_points = 0

    rsi_value = _rsi(closes, 14)
    if 50 <= rsi_value <= 65:
        rsi_points = 10
    elif 45 <= rsi_value < 50 or 65 < rsi_value <= 70:
        rsi_points = 7
    elif 40 <= rsi_value < 45 or 70 < rsi_value <= 75:
        rsi_points = 4
    else:
        rsi_points = 0

    order_block = _order_block_analysis(rows)
    components = {
        "trend": trend,
        "breakout_pullback": breakout,
        "relative_volume": volume_points,
        "rsi_confirmation": rsi_points,
        "order_block": order_block["score"],
    }
    points = sum(value for value in components.values() if value is not None)
    reasons = []
    if trend >= 16:
        reasons.append("روند قیمت و میانگین‌های ۲۰ و ۵۰ دوره‌ای صعودی است")
    elif trend <= 8:
        reasons.append("روند هنوز تأیید صعودی کافی ندارد")
    if breakout >= 16:
        reasons.append("قیمت از سقف ۲۰ دورهٔ قبلی عبور کرده یا آن را معتبر بازآزمایی کرده است")
    elif breakout <= 5:
        reasons.append("شکست معتبر محدودهٔ ۲۰ دوره‌ای مشاهده نشده است")
    if relative_volume >= 1.5:
        reasons.append("حجم دورهٔ اخیر بالاتر از میانگین ۲۰ دورهٔ قبل است")
    else:
        reasons.append("افزایش برجستهٔ حجم نسبت به میانگین ۲۰ دوره‌ای دیده نمی‌شود")
    reasons.append(f"RSI تأییدی: {rsi_value:.1f}؛ این شاخص فیلتر حذف‌کننده نیست")

    return {
        "status": "partial_technical_analysis",
        "candles_validated": len(rows),
        "technical_points": points,
        "technical_max_points": 75,
        "technical_percent": round(points / 75 * 100, 1),
        "components": components,
        "indicators": {
            "sma20": round(sma20, 4),
            "sma50": round(sma50, 4),
            "rsi14": round(rsi_value, 2),
            "relative_volume20": round(relative_volume, 3),
            "previous_20_period_high": round(previous_high, 4),
        },
        "reasons": reasons,
        "order_block": order_block,
        "missing_components": [
            "real_money_flow",
            "buyer_strength",
        ],
        "note": (
            "This is a 75-point technical subscore. Investor-flow inputs are separate; "
            "a missing or invalid order-block calculation is never replaced with guessed points."
        ),
        "signals_created": 0,
        "trading_enabled": False,
    }

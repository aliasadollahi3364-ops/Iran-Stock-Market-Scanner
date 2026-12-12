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


def analyze_ohlcv(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """Score trend, breakout/retest, relative volume and RSI confirmation.

    Maximum is 65 points. Order flow, buyer strength and order-block structure
    are intentionally not inferred from OHLCV and remain unscored.
    """
    rows = _valid_candles(candles if isinstance(candles, list) else [])
    if len(rows) < 50:
        return {
            "status": "insufficient_data",
            "candles_validated": len(rows),
            "minimum_candles": 50,
            "technical_points": None,
            "technical_max_points": 65,
            "technical_percent": None,
            "missing_components": [
                "real_money_flow",
                "buyer_strength",
                "order_block",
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

    components = {
        "trend": trend,
        "breakout_pullback": breakout,
        "relative_volume": volume_points,
        "rsi_confirmation": rsi_points,
    }
    points = sum(components.values())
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
        "technical_max_points": 65,
        "technical_percent": round(points / 65 * 100, 1),
        "components": components,
        "indicators": {
            "sma20": round(sma20, 4),
            "sma50": round(sma50, 4),
            "rsi14": round(rsi_value, 2),
            "relative_volume20": round(relative_volume, 3),
            "previous_20_period_high": round(previous_high, 4),
        },
        "reasons": reasons,
        "missing_components": [
            "real_money_flow",
            "buyer_strength",
            "order_block",
        ],
        "note": (
            "This is an OHLCV-only technical subscore, not a final 0-100 stock rating. "
            "Unavailable order-flow and order-block inputs are not guessed."
        ),
        "signals_created": 0,
        "trading_enabled": False,
    }

"""Multi-timeframe order-block detection from validated OHLCV candles."""
from __future__ import annotations

from math import isfinite
from typing import Any


def _clean(rows: list[dict[str, Any]]) -> list[dict[str, float]]:
    clean = []
    for row in rows if isinstance(rows, list) else []:
        try:
            item = {key: float(row[key]) for key in ("open", "high", "low", "close", "volume")}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not all(isfinite(value) for value in item.values()):
            continue
        if min(item["open"], item["high"], item["low"], item["close"]) <= 0:
            continue
        if item["volume"] < 0 or item["low"] > min(item["open"], item["close"]):
            continue
        if item["high"] < max(item["open"], item["close"]):
            continue
        clean.append(item)
    return clean


def _atr(rows: list[dict[str, float]], period: int = 14) -> float:
    ranges = []
    for index in range(1, len(rows)):
        current = rows[index]
        previous_close = rows[index - 1]["close"]
        ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close),
        ))
    tail = ranges[-period:]
    return sum(tail) / len(tail) if len(tail) == period else 0.0


def _find_zone(rows: list[dict[str, float]], direction: str, atr: float) -> dict[str, Any] | None:
    start = max(6, len(rows) - 30)
    for impulse_index in range(len(rows) - 1, start - 1, -1):
        impulse = rows[impulse_index]
        prior = rows[impulse_index - 5:impulse_index]
        if len(prior) < 5:
            continue
        if direction == "bullish":
            displacement = impulse["close"] - impulse["open"]
            broke_structure = impulse["close"] > max(row["high"] for row in prior)
            origin_index = next(
                (i for i in range(impulse_index - 1, max(-1, impulse_index - 5), -1)
                 if rows[i]["close"] < rows[i]["open"]),
                None,
            )
        else:
            displacement = impulse["open"] - impulse["close"]
            broke_structure = impulse["close"] < min(row["low"] for row in prior)
            origin_index = next(
                (i for i in range(impulse_index - 1, max(-1, impulse_index - 5), -1)
                 if rows[i]["close"] > rows[i]["open"]),
                None,
            )
        if displacement < 1.2 * atr or not broke_structure or origin_index is None:
            continue
        origin = rows[origin_index]
        if direction == "bullish":
            zone_low, zone_high = origin["low"], origin["open"]
            invalidated = any(row["close"] < zone_low for row in rows[origin_index + 1:])
            touches = sum(
                1 for row in rows[impulse_index + 1:]
                if row["low"] <= zone_high and row["high"] >= zone_low
            )
        else:
            zone_low, zone_high = origin["open"], origin["high"]
            invalidated = any(row["close"] > zone_high for row in rows[origin_index + 1:])
            touches = sum(
                1 for row in rows[impulse_index + 1:]
                if row["high"] >= zone_low and row["low"] <= zone_high
            )
        if invalidated or zone_high <= zone_low:
            continue
        quality = 10 if touches == 0 else 7 if touches == 1 else 4 if touches == 2 else 1
        return {
            "status": "valid_" + direction + "_order_block",
            "direction": direction,
            "zone_low": round(zone_low, 4),
            "zone_high": round(zone_high, 4),
            "atr": round(atr, 4),
            "origin_candle_index": origin_index,
            "impulse_candle_index": impulse_index,
            "mitigation_touches": touches,
            "quality_score": quality,
            "freshness": "fresh" if touches == 0 else "mitigated",
            "invalidated": False,
        }
    return None


def analyze_multi_timeframe_order_blocks(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the latest valid bullish and bearish OBs; unknown data stays unavailable."""
    rows = _clean(candles)
    if len(rows) < 20:
        return {
            "status": "insufficient_data",
            "candles_validated": len(rows),
            "minimum_candles": 20,
            "bullish": None,
            "bearish": None,
        }
    atr = _atr(rows)
    if atr <= 0:
        return {
            "status": "insufficient_data",
            "candles_validated": len(rows),
            "minimum_candles": 20,
            "bullish": None,
            "bearish": None,
        }
    bullish = _find_zone(rows, "bullish", atr)
    bearish = _find_zone(rows, "bearish", atr)
    return {
        "status": "analyzed",
        "timeframe_candles": len(rows),
        "atr14": round(atr, 4),
        "bullish": bullish or {"status": "no_valid_bullish_order_block"},
        "bearish": bearish or {"status": "no_valid_bearish_order_block"},
        "note": "Bearish blocks are treated as overhead supply/resistance context; no short-selling signal is created.",
    }


def analyze_15m_order_block_entry(
    candles: list[dict[str, Any]], zone_low: float, zone_high: float
) -> dict[str, Any]:
    """Require a completed 15m bullish reclaim from the aligned 1h OB zone."""
    rows = _clean(candles)
    try:
        low_level, high_level = float(zone_low), float(zone_high)
    except (TypeError, ValueError, OverflowError):
        low_level, high_level = 0.0, 0.0
    if (
        not isfinite(low_level) or not isfinite(high_level)
        or low_level <= 0 or high_level <= low_level
    ):
        return {"status": "invalid_order_block_zone", "signal_ready": False}
    if len(rows) < 3:
        return {
            "status": "insufficient_data",
            "candles_validated": len(rows),
            "minimum_candles": 3,
            "signal_ready": False,
        }
    last, previous = rows[-1], rows[-2]
    tolerance = (high_level - low_level) * 0.15
    touched = last["low"] <= high_level + tolerance and last["high"] >= low_level
    reclaimed = last["close"] > last["open"] and last["close"] > high_level
    broke_previous_high = last["close"] > previous["high"]
    if touched and reclaimed and broke_previous_high:
        return {
            "status": "15m_order_block_reclaim_confirmed",
            "signal_ready": True,
            "zone_low": round(low_level, 4),
            "zone_high": round(high_level, 4),
            "retest_low": round(last["low"], 4),
            "confirmation_close": round(last["close"], 4),
            "confirmation": "completed 15m candle touched the 1h bullish OB, closed above the zone and previous candle high",
            "signals_created": 0,
            "trading_enabled": False,
        }
    if last["close"] < low_level:
        status = "15m_order_block_invalidated"
    elif not touched:
        status = "15m_waiting_for_order_block_retest"
    else:
        status = "15m_order_block_reaction_not_confirmed"
    return {
        "status": status,
        "signal_ready": False,
        "zone_low": round(low_level, 4),
        "zone_high": round(high_level, 4),
        "last_low": round(last["low"], 4),
        "last_close": round(last["close"], 4),
        "signals_created": 0,
        "trading_enabled": False,
    }

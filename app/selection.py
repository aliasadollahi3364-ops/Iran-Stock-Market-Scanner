"""Ranking core for candidates whose market data and instrument type are validated."""
from __future__ import annotations
from math import isfinite
from typing import Any

DEFAULT_SELECTION_LIMIT = 50
ALLOWED_HORIZONS = {"short_term", "long_term"}


def select_top_stocks(candidates: list[dict[str, Any]], limit: int = DEFAULT_SELECTION_LIMIT) -> list[dict[str, Any]]:
    """Return at most 50 unique, validated common-stock candidates.

    Required fields: symbol, instrument_type='common_stock', data_validated=True,
    horizon, score (0..100), and a non-empty list of reasons.
    This function does not fetch data or manufacture scores.
    """
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("Selection limit must be a positive integer")

    best_by_symbol: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        symbol = str(candidate.get("symbol") or "").strip()
        if not symbol or candidate.get("instrument_type") != "common_stock":
            continue
        if candidate.get("data_validated") is not True:
            continue
        if candidate.get("horizon") not in ALLOWED_HORIZONS:
            continue
        try:
            score = float(candidate.get("score"))
        except (TypeError, ValueError):
            continue
        if not isfinite(score) or not 0 <= score <= 100:
            continue
        reasons = candidate.get("reasons")
        if not isinstance(reasons, list) or not reasons or not all(
            isinstance(reason, str) and reason.strip() for reason in reasons
        ):
            continue
        item = dict(candidate)
        item["symbol"] = symbol
        item["score"] = score
        item["reasons"] = [reason.strip() for reason in reasons]
        old = best_by_symbol.get(symbol)
        if old is None or score > old["score"]:
            best_by_symbol[symbol] = item

    ranked = sorted(best_by_symbol.values(), key=lambda item: (-item["score"], item["symbol"]))
    return ranked[:min(limit, DEFAULT_SELECTION_LIMIT)]


def rank_by_horizon(
    candidates: list[dict[str, Any]],
    limit: int = DEFAULT_SELECTION_LIMIT,
) -> dict[str, Any]:
    """Rank short- and long-term scores separately under one shared unique-ticker cap."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= DEFAULT_SELECTION_LIMIT:
        raise ValueError("Selection limit must be between 1 and 50")

    by_symbol: dict[str, dict[str, dict[str, Any]]] = {}
    rejected = {"short_term": 0, "long_term": 0}
    for item in candidates if isinstance(candidates, list) else []:
        if not isinstance(item, dict):
            continue
        horizon = item.get("horizon")
        if horizon not in ALLOWED_HORIZONS:
            continue
        symbol = str(item.get("symbol") or "").strip()
        try:
            score = float(item.get("score"))
        except (TypeError, ValueError, OverflowError):
            score = float("nan")
        reasons = item.get("reasons")
        valid = (
            bool(symbol)
            and item.get("instrument_type") == "common_stock"
            and item.get("data_validated") is True
            and isfinite(score)
            and 0 <= score <= 100
            and isinstance(reasons, list)
            and bool(reasons)
            and all(isinstance(reason, str) and reason.strip() for reason in reasons)
        )
        if not valid:
            rejected[horizon] += 1
            continue
        normalized = {
            **item,
            "symbol": symbol,
            "score": score,
            "reasons": [reason.strip() for reason in reasons],
        }
        old = by_symbol.setdefault(symbol, {}).get(horizon)
        if old is None or score > old["score"]:
            by_symbol[symbol][horizon] = normalized

    priority = sorted(
        by_symbol,
        key=lambda symbol: (
            max(record["score"] for record in by_symbol[symbol].values()),
            symbol,
        ),
        reverse=True,
    )
    selected = set(priority[:limit])
    result: dict[str, list[dict[str, Any]]] = {"short_term": [], "long_term": []}
    for horizon in ("short_term", "long_term"):
        ranked = [
            by_symbol[symbol][horizon]
            for symbol in selected
            if horizon in by_symbol[symbol]
        ]
        ranked.sort(key=lambda record: (-record["score"], record["symbol"]))
        for rank, record in enumerate(ranked, start=1):
            result[horizon].append({**record, "rank": rank})

    return {
        "status": "ranked" if selected else "no_complete_candidates",
        "maximum_unique_symbols": limit,
        "selected_unique_symbols": len(selected),
        "short_term_count": len(result["short_term"]),
        "long_term_count": len(result["long_term"]),
        "short_term": result["short_term"],
        "long_term": result["long_term"],
        "rejected_incomplete_or_invalid": rejected,
        "signals_created": 0,
        "trading_enabled": False,
        "note": "One shared cap applies across both horizons. A symbol may appear in both lists but counts once. Only complete scores from validated common stocks are ranked.",
    }


def score_short_term_setup(
    four_hour: dict[str, Any],
    one_hour: dict[str, Any],
    entry_15m: dict[str, Any] | None,
) -> dict[str, Any]:
    """Score 4h/1h bullish OB quality, zone alignment, and closed 15m confirmation."""
    four = four_hour.get("bullish") if isinstance(four_hour, dict) else None
    one = one_hour.get("bullish") if isinstance(one_hour, dict) else None
    if not (
        isinstance(four, dict) and four.get("status") == "valid_bullish_order_block"
        and isinstance(one, dict) and one.get("status") == "valid_bullish_order_block"
    ):
        return {
            "status": "insufficient_data",
            "final_score": None,
            "ranking_enabled": False,
            "reason": "both valid 4h and 1h bullish order blocks are required",
        }
    try:
        four_quality = float(four["quality_score"])
        one_quality = float(one["quality_score"])
        four_low, four_high = float(four["zone_low"]), float(four["zone_high"])
        one_low, one_high = float(one["zone_low"]), float(one["zone_high"])
        four_atr = float(four_hour["atr14"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return {
            "status": "insufficient_data",
            "final_score": None,
            "ranking_enabled": False,
            "reason": "order-block quality, zone, or ATR data is missing",
        }
    if (
        not all(isfinite(x) for x in (four_quality, one_quality, four_low, four_high, one_low, one_high, four_atr))
        or not (0 <= four_quality <= 10 and 0 <= one_quality <= 10)
        or min(four_low, one_low, four_atr) <= 0
        or four_high <= four_low or one_high <= one_low
    ):
        return {
            "status": "insufficient_data",
            "final_score": None,
            "ranking_enabled": False,
            "reason": "order-block values are invalid",
        }
    gap = max(0.0, max(four_low, one_low) - min(four_high, one_high))
    aligned = (
        max(four_low, one_low) <= min(four_high, one_high)
        or gap <= 0.5 * four_atr
    )
    confirmed = isinstance(entry_15m, dict) and entry_15m.get("signal_ready") is True
    components = {
        "four_hour_order_block": round(four_quality * 2.5),
        "one_hour_order_block": round(one_quality * 2.5),
        "four_hour_one_hour_confluence": 25 if aligned else 0,
        "fifteen_minute_confirmation": 25 if confirmed else 0,
    }
    score = sum(components.values())
    reasons = [
        f"کیفیت اردربلاک ۴ساعته: {four_quality:g} از ۱۰",
        f"کیفیت اردربلاک یک‌ساعته: {one_quality:g} از ۱۰",
        "هم‌راستایی محدوده‌های ۴ساعته و یک‌ساعته تأیید شد" if aligned else "محدوده‌های ۴ساعته و یک‌ساعته هم‌راستا نیستند",
        "تأیید کندل بسته‌شده ۱۵دقیقه‌ای دریافت شد" if confirmed else "هنوز تأیید ورود ۱۵دقیقه‌ای دریافت نشده است",
    ]
    return {
        "status": "complete_score",
        "horizon": "short_term",
        "final_score": score,
        "maximum_available_points": 100,
        "classification": "entry_confirmed" if aligned and confirmed else "watchlist_candidate" if score >= 70 else "monitor" if score >= 55 else "discard",
        "components": components,
        "entry_ready": aligned and confirmed,
        "reasons": reasons,
        "ranking_enabled": True,
        "signals_created": 0,
        "trading_enabled": False,
    }


def build_liquidity_candidate_pool(
    symbols: list[dict[str, Any]],
    limit: int = DEFAULT_SELECTION_LIMIT,
) -> dict[str, Any]:
    """Build a liquidity-only prefilter from the live market watch, not a buy ranking."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= DEFAULT_SELECTION_LIMIT:
        raise ValueError("Candidate pool limit must be between 1 and 50")
    eligible: dict[str, dict[str, Any]] = {}
    excluded = {"non_common_stock": 0, "invalid_market_data": 0}
    for row in symbols if isinstance(symbols, list) else []:
        if not isinstance(row, dict):
            excluded["invalid_market_data"] += 1
            continue
        if row.get("instrument_type") != "common_stock":
            excluded["non_common_stock"] += 1
            continue
        symbol = str(row.get("symbol") or "").strip()
        try:
            price = float(row.get("last_price_rial"))
            volume = float(row.get("volume"))
            traded_value = float(row.get("traded_value_rial"))
        except (TypeError, ValueError, OverflowError):
            excluded["invalid_market_data"] += 1
            continue
        if (
            not symbol or not all(isfinite(value) for value in (price, volume, traded_value))
            or price <= 0 or volume <= 0 or traded_value <= 0
        ):
            excluded["invalid_market_data"] += 1
            continue
        candidate = {
            "symbol": symbol,
            "name": str(row.get("name") or symbol),
            "ins_code": str(row.get("ins_code") or ""),
            "instrument_type": "common_stock",
            "last_price_rial": price,
            "volume": int(volume),
            "traded_value_rial": traded_value,
            "source": row.get("source") or "TSETMC market watch",
            "prefilter_metric": "traded_value_rial",
        }
        old = eligible.get(symbol)
        if old is None or candidate["traded_value_rial"] > old["traded_value_rial"]:
            eligible[symbol] = candidate
    ranked = sorted(
        eligible.values(),
        key=lambda item: (-item["traded_value_rial"], item["symbol"]),
    )[:limit]
    return {
        "status": "liquidity_prefilter_only",
        "candidate_count": len(ranked),
        "maximum_candidates": limit,
        "eligible_common_stocks": len(eligible),
        "excluded": excluded,
        "candidates": ranked,
        "final_selection_ready": False,
        "note": "These are liquidity prefilter candidates only, not the 50 best stocks and not buy recommendations. Full horizon-specific scores and validated history are required before final ranking.",
    }

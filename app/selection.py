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

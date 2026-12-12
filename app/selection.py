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

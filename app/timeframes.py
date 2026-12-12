"""Timeframe aggregation using real daily market candles only."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def build_weekly_candles(daily_candles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate daily candles into Iran trading weeks (Saturday through Friday).

    Only dates present in the source are included; no missing sessions or prices
    are synthesized. The final week may be incomplete.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for candle in daily_candles:
        try:
            session_date = date.fromisoformat(str(candle["date"]))
            week_start = session_date - timedelta(days=(session_date.weekday() - 5) % 7)
            key = week_start.isoformat()
            values = {
                "open": float(candle["open"]),
                "high": float(candle["high"]),
                "low": float(candle["low"]),
                "close": float(candle["close"]),
                "volume": int(candle["volume"]),
                "trade_count": int(candle.get("trade_count") or 0),
            }
            if min(values["open"], values["high"], values["low"], values["close"]) <= 0:
                continue
            if values["low"] > min(values["open"], values["close"]):
                continue
            if values["high"] < max(values["open"], values["close"]):
                continue
            if values["low"] > values["high"] or values["volume"] < 0 or values["trade_count"] < 0:
                continue
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        grouped.setdefault(key, []).append({**values, "date": session_date.isoformat()})

    weekly: list[dict[str, Any]] = []
    for week_start in sorted(grouped):
        rows = sorted(grouped[week_start], key=lambda item: item["date"])
        weekly.append({
            "week_start": week_start,
            "first_session": rows[0]["date"],
            "last_session": rows[-1]["date"],
            "open": rows[0]["open"],
            "high": max(row["high"] for row in rows),
            "low": min(row["low"] for row in rows),
            "close": rows[-1]["close"],
            "volume": sum(row["volume"] for row in rows),
            "trade_count": sum(row["trade_count"] for row in rows),
            "trading_days": len(rows),
            "source": "TSETMC daily candles aggregated; no synthetic sessions",
        })
    return weekly

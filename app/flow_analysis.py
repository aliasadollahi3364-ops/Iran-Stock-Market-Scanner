"""Conservative multi-session investor-flow analysis using real TSETMC rows."""
from __future__ import annotations

from math import isfinite
from typing import Any


def analyze_investor_flow(rows: list[dict[str, Any]], minimum_sessions: int = 5) -> dict[str, Any]:
    """Return 25-point flow components only when enough valid sessions exist."""
    if not isinstance(rows, list):
        return {"status": "insufficient_data", "reason": "history must be a list"}

    valid: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        date = str(row.get("date", ""))
        individual = row.get("individual")
        if not date or date in seen or not isinstance(individual, dict):
            continue
        values: dict[str, int] = {}
        try:
            for key in (
                "buy_value_rial", "buy_count", "sell_value_rial", "sell_count"
            ):
                value = int(individual[key])
                if value < 0:
                    raise ValueError
                values[key] = value
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        valid.append({"date": date, "individual": values})
        seen.add(date)

    valid.sort(key=lambda item: item["date"])
    if len(valid) < minimum_sessions:
        return {
            "status": "insufficient_data",
            "valid_sessions": len(valid),
            "minimum_sessions": minimum_sessions,
            "real_money_flow_score": None,
            "buyer_strength_score": None,
            "max_flow_points": 25,
        }

    buy_value = sum(x["individual"]["buy_value_rial"] for x in valid)
    sell_value = sum(x["individual"]["sell_value_rial"] for x in valid)
    buy_count = sum(x["individual"]["buy_count"] for x in valid)
    sell_count = sum(x["individual"]["sell_count"] for x in valid)
    total_value = buy_value + sell_value
    net_flow = buy_value - sell_value

    average_buy = buy_value / buy_count if buy_count else None
    average_sell = sell_value / sell_count if sell_count else None
    buyer_ratio = (
        average_buy / average_sell
        if average_buy is not None and average_sell not in (None, 0)
        else None
    )
    net_flow_ratio = net_flow / total_value if total_value else None

    if net_flow_ratio is None:
        flow_score = None
    elif net_flow_ratio >= 0.10:
        flow_score = 15
    elif net_flow_ratio >= 0.05:
        flow_score = 12
    elif net_flow_ratio >= 0:
        flow_score = 8
    elif net_flow_ratio >= -0.05:
        flow_score = 4
    else:
        flow_score = 0

    if buyer_ratio is None or not isfinite(buyer_ratio):
        strength_score = None
    elif buyer_ratio >= 1.5:
        strength_score = 10
    elif buyer_ratio >= 1.2:
        strength_score = 8
    elif buyer_ratio >= 1.0:
        strength_score = 6
    elif buyer_ratio >= 0.8:
        strength_score = 3
    else:
        strength_score = 0

    if flow_score is None or strength_score is None:
        return {
            "status": "insufficient_data",
            "valid_sessions": len(valid),
            "reason": "zero turnover or missing individual buyer/seller counts",
            "real_money_flow_score": flow_score,
            "buyer_strength_score": strength_score,
            "max_flow_points": 25,
        }

    positive_sessions = sum(
        1 for x in valid
        if x["individual"]["buy_value_rial"] > x["individual"]["sell_value_rial"]
    )
    return {
        "status": "analyzed",
        "valid_sessions": len(valid),
        "from_date": valid[0]["date"],
        "to_date": valid[-1]["date"],
        "individual_buy_value_rial": buy_value,
        "individual_sell_value_rial": sell_value,
        "net_money_flow_rial": net_flow,
        "net_money_flow_toman": net_flow / 10,
        "net_flow_to_total_individual_value_ratio": net_flow_ratio,
        "average_buy_value_per_buyer_rial": average_buy,
        "average_sell_value_per_seller_rial": average_sell,
        "buyer_to_seller_average_value_ratio": buyer_ratio,
        "positive_net_flow_sessions": positive_sessions,
        "real_money_flow_score": flow_score,
        "buyer_strength_score": strength_score,
        "max_flow_points": 25,
        "note": "Scores are flow subcomponents only, not a complete stock score or trade signal.",
    }

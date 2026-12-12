"""Validation and conservative analysis of normalized company financial statements."""
from __future__ import annotations

import math
from urllib.parse import urlparse
from datetime import date

REQUIRED_FIELDS = (
    "period_end", "revenue", "gross_profit", "operating_profit",
    "net_profit", "total_assets", "total_liabilities", "equity",
    "operating_cash_flow", "source_url", "currency", "unit", "statement_basis",
)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _valid_period(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value[:10])
        return True
    except ValueError:
        return False


def _ratio(numerator: float, denominator: float) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / abs(denominator), 4)


def analyze_fundamentals(current: dict, previous: dict | None = None) -> dict:
    """Analyze already-normalized, same-unit, same-basis financial data.

    Values must be in one consistent currency/unit and comparable periods.
    This function does not fetch, infer, or fabricate financial statement data.
    """
    if not isinstance(current, dict):
        raise ValueError("current financial period must be an object")
    missing = [field for field in REQUIRED_FIELDS if field not in current]
    if missing:
        return {
            "status": "insufficient_data", "missing_fields": missing,
            "score": None, "trade_signal": False,
        }
    if not _valid_period(current.get("period_end")):
        return {"status": "invalid_period", "score": None, "trade_signal": False}
    parsed_source = urlparse(str(current.get("source_url", "")))
    if parsed_source.scheme != "https" or (parsed_source.hostname or "").lower() not in {"codal.ir", "www.codal.ir"}:
        return {"status": "unverified_source", "score": None, "trade_signal": False}
    if not all(str(current.get(key, "")).strip() for key in ("currency", "unit", "statement_basis")):
        return {"status": "missing_comparability_metadata", "score": None, "trade_signal": False}
    if str(current.get("unit", "")).strip().lower() in {"unknown", "unknown_from_report_html", "unknown_unit"}:
        return {"status": "unknown_financial_unit", "score": None, "trade_signal": False}
    numeric_fields = (
        "revenue", "gross_profit", "operating_profit", "net_profit",
        "total_assets", "total_liabilities", "equity", "operating_cash_flow",
    )
    values = {field: _number(current.get(field)) for field in numeric_fields}
    invalid = [field for field, value in values.items() if value is None]
    if invalid:
        return {
            "status": "invalid_financial_values", "invalid_fields": invalid,
            "score": None, "trade_signal": False,
        }
    revenue = values["revenue"]
    assets = values["total_assets"]
    liabilities = values["total_liabilities"]
    equity = values["equity"]
    if revenue <= 0 or assets <= 0 or liabilities < 0:
        return {"status": "invalid_financial_relationships", "score": None, "trade_signal": False}
    if abs((assets - liabilities) - equity) > max(abs(assets) * 0.05, 1.0):
        return {
            "status": "balance_sheet_mismatch", "score": None,
            "trade_signal": False,
            "note": "معادله دارایی = بدهی + حقوق مالکانه با اختلاف بیش از ۵٪ سازگار نیست.",
        }
    gross_margin = _ratio(values["gross_profit"], revenue)
    operating_margin = _ratio(values["operating_profit"], revenue)
    net_margin = _ratio(values["net_profit"], revenue)
    debt_to_assets = _ratio(liabilities, assets)
    debt_to_equity = _ratio(liabilities, equity) if equity > 0 else None
    cash_flow_positive = values["operating_cash_flow"] > 0
    checks = {
        "gross_margin_positive": values["gross_profit"] > 0,
        "operating_profit_positive": values["operating_profit"] > 0,
        "net_profit_positive": values["net_profit"] > 0,
        "operating_cash_flow_positive": cash_flow_positive,
        "equity_positive": equity > 0,
        "debt_to_assets_below_70pct": debt_to_assets is not None and debt_to_assets < 0.70,
    }
    score = sum(1 for passed in checks.values() if passed) * 100 // len(checks)
    growth = None
    previous_status = "not_available"
    if previous is not None:
        if not isinstance(previous, dict) or not _valid_period(previous.get("period_end")):
            previous_status = "invalid_previous_period"
        else:
            prior_revenue = _number(previous.get("revenue"))
            prior_profit = _number(previous.get("net_profit"))
            if prior_revenue is None or prior_profit is None or prior_revenue <= 0:
                previous_status = "invalid_previous_values"
            else:
                growth = {
                    "revenue_growth": round((revenue - prior_revenue) / abs(prior_revenue), 4),
                    "net_profit_growth": (
                        round((values["net_profit"] - prior_profit) / abs(prior_profit), 4)
                        if prior_profit != 0 else None
                    ),
                    "comparison_period_end": previous["period_end"],
                }
                previous_status = "comparable_period_values_supplied"
                if any(previous.get(key) != current.get(key) for key in ("currency", "unit", "statement_basis")):
                    growth = None
                    previous_status = "incomparable_currency_unit_or_basis"
    return {
        "status": "analyzed",
        "period_end": current["period_end"],
        "profitability": {
            "gross_margin": gross_margin,
            "operating_margin": operating_margin,
            "net_margin": net_margin,
        },
        "leverage": {
            "debt_to_assets": debt_to_assets,
            "debt_to_equity": debt_to_equity,
        },
        "cash_flow": {"operating_cash_flow": values["operating_cash_flow"], "positive": cash_flow_positive},
        "checks": checks,
        "growth": growth,
        "previous_period_status": previous_status,
        "score": score,
        "maximum_score": 100,
        "score_note": "امتیاز فقط غربالگری ساده صورت‌های مالی است؛ بدون مقایسه صنعت، کیفیت حسابرسی و روند چندساله، معیار خرید نیست.",
        "trade_signal": False,
        "source_validation_required": True,
    }
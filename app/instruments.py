"""Conservative TSETMC asset-type classification.

Only the documented yVal=300 code is accepted as a common stock.
Missing or unknown codes are never inferred from ticker/name text.
"""
from __future__ import annotations


def classify_asset_type(raw_code: object) -> str:
    if raw_code is None or isinstance(raw_code, bool):
        return "unclassified"
    try:
        code = int(str(raw_code).strip())
    except (TypeError, ValueError):
        return "unclassified"
    if code == 300:
        return "common_stock"
    if code == 301:
        return "preemptive_right"
    if code == 302:
        return "fund_unit"
    return "other_instrument"


def is_common_stock(raw_code: object) -> bool:
    return classify_asset_type(raw_code) == "common_stock"

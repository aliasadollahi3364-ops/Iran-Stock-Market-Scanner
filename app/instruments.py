"""Conservative TSETMC yVal asset-type classification.

Known common-share codes include 300 (TSE), 303 (Fara Bourse),
and 309 (base market). Unknown codes are never inferred from ticker text.
"""
from __future__ import annotations


def classify_asset_type(raw_code: object) -> str:
    if raw_code is None or isinstance(raw_code, bool):
        return "unclassified"
    try:
        code = int(str(raw_code).strip())
    except (TypeError, ValueError):
        return "unclassified"

    if code in (300, 303, 309):
        return "common_stock"
    if code == 302:
        return "fund_unit"
    if code in (301, 304):
        return "other_instrument"
    return "other_instrument"


def is_common_stock(raw_code: object) -> bool:
    return classify_asset_type(raw_code) == "common_stock"

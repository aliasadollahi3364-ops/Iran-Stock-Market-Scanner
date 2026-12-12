"""Conservative Persian-language tone tagging for news triage, not trading signals."""
from __future__ import annotations

import re

POSITIVE_PHRASES = (
    "افزایش نرخ فروش", "رشد نرخ فروش", "افزایش فروش", "رشد فروش",
    "افزایش سود خالص", "رشد سودآوری", "افزایش تولید", "افزایش صادرات",
    "انعقاد قرارداد", "قرارداد جدید", "بهره برداری", "افزایش درآمد عملیاتی",
)
NEGATIVE_PHRASES = (
    "کاهش نرخ فروش", "کاهش فروش", "افت فروش", "کاهش سود", "افزایش زیان",
    "زیان انباشته", "کاهش تولید", "لغو قرارداد",
    "فسخ قرارداد", "عدم ایفای تعهد", "عدم پرداخت", "قطعی برق", "قطعی گاز",
    "جریمه", "ورشکستگی", "ابطال مجوز",
)
AMBIGUOUS_PHRASES = (
    "افزایش سرمایه", "تغییر مدیرعامل", "مجمع عمومی", "توقف نماد", "تعلیق نماد",
    "شفاف سازی", "افشای اطلاعات", "پرداخت سود",
)


def _normalize(text: str) -> str:
    text = str(text or "").replace("ي", "ی").replace("ك", "ک")
    text = text.replace("\u200c", " ").replace("ـ", " ")
    return re.sub(r"\s+", " ", text).strip()



EVENT_CATEGORIES = {
    "sales_and_revenue": ("فروش", "درآمد عملیاتی", "نرخ فروش", "مقدار فروش"),
    "profitability": ("سود خالص", "سود عملیاتی", "سود ناخالص", "زیان"),
    "production_and_operations": ("تولید", "ظرفیت تولید", "توقف تولید", "بهره برداری"),
    "debt_and_liquidity": ("بدهی", "تسهیلات", "جریان نقد", "مطالبات", "پرداخت"),
    "contracts_and_exports": ("قرارداد", "صادرات", "مناقصه", "سفارش"),
    "regulatory_and_governance": ("مجوز", "تعلیق", "توقف نماد", "مدیرعامل", "هیئت مدیره"),
    "capital_and_dividend": ("افزایش سرمایه", "سود نقدی", "تقسیم سود", "حق تقدم"),
}


def _extract_explicit_percentages(body: str) -> list[dict]:
    digits = body.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    results = []
    for match in re.finditer(r"(?<![\w.])([+-]?\d+(?:[.,]\d+)?)\s*(?:درصد|٪|%)", digits):
        start, end = match.span()
        results.append({
            "value_percent": float(match.group(1).replace(",", ".")),
            "text": digits[max(0, start - 35):min(len(digits), end + 35)],
            "interpretation": "explicit_number_only_direction_and_materiality_not_inferred",
        })
    return results


def analyze_news_tone(item: dict, watchlist_symbols: list[str] | None = None) -> dict:
    """Tag wording only. Official publication does not prove economic impact."""
    title = _normalize(item.get("title", ""))
    summary = _normalize(item.get("summary", ""))
    body = f"{title} {summary}"
    positive = [phrase for phrase in POSITIVE_PHRASES if phrase in body]
    negative = [phrase for phrase in NEGATIVE_PHRASES if phrase in body]
    ambiguous = [phrase for phrase in AMBIGUOUS_PHRASES if phrase in body]
    if positive and negative:
        tone = "mixed"
    elif positive:
        tone = "positive_wording"
    elif negative:
        tone = "negative_wording"
    elif ambiguous:
        tone = "neutral_or_context_dependent"
    else:
        tone = "unclear"
    hits = len(positive) + len(negative)
    event_categories = [
        category for category, phrases in EVENT_CATEGORIES.items()
        if any(_normalize(phrase) in body for phrase in phrases)
    ]
    explicit_percentages = _extract_explicit_percentages(body)
    confidence = "medium" if hits >= 2 and not (positive and negative) else "low"
    symbols = []
    for symbol in watchlist_symbols or []:
        candidate = _normalize(symbol)
        if candidate and re.search(rf"(?<![\w]){re.escape(candidate)}(?![\w])", body):
            symbols.append(candidate)
    source_type = item.get("source_type", "")
    if source_type == "codal":
        source_label = "official_codal_document"
        publisher = "کدال"
        source_status = "published_by_official_source"
    elif source_type == "supervisor":
        source_label = "official_supervisor_message"
        publisher = "پیام ناظر"
        source_status = "published_by_official_source"
    elif source_type in {"media_irna", "media_mehr"}:
        source_label = "media_report_not_official"
        publisher = "ایرنا" if source_type == "media_irna" else "مهر"
        rumor_terms = ("شایعه", "شنیده ها", "شنیده می شود", "تایید نشده", "تأیید نشده")
        source_status = (
            "unconfirmed_claim_reported_by_media"
            if any(_normalize(term) in body for term in rumor_terms)
            else "media_report_not_official"
        )
    else:
        source_label = "unverified_source_type"
        publisher = "ناشناخته"
        source_status = "unverified"
    return {
        "source_label": source_label,
        "publisher": publisher,
        "source_status": source_status,
        "tone": tone,
        "tone_confidence": confidence,
        "positive_phrases": positive,
        "negative_phrases": negative,
        "context_dependent_phrases": ambiguous,
        "event_categories": event_categories,
        "explicit_percentages": explicit_percentages,
        "mentioned_watchlist_symbols": symbols,
        "economic_impact": "unknown_requires_company_financial_context",
        "trade_signal": False,
        "note": "این برچسب فقط لحن متن را نشان می‌دهد؛ اثر اقتصادی و جهت قیمت بدون بررسی صورت‌های مالی، شرایط شرکت و واکنش بازار قابل نتیجه‌گیری نیست.",
    }
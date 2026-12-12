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
    "زیان انباشته", "کاهش تولید", "توقف نماد", "تعلیق نماد", "لغو قرارداد",
    "فسخ قرارداد", "عدم ایفای تعهد", "عدم پرداخت", "قطعی برق", "قطعی گاز",
    "جریمه", "ورشکستگی", "ابطال مجوز",
)
AMBIGUOUS_PHRASES = (
    "افزایش سرمایه", "تغییر مدیرعامل", "مجمع عمومی", "توقف نماد",
    "شفاف سازی", "افشای اطلاعات", "پرداخت سود",
)


def _normalize(text: str) -> str:
    text = str(text or "").replace("ي", "ی").replace("ك", "ک")
    text = text.replace("\u200c", " ").replace("ـ", " ")
    return re.sub(r"\s+", " ", text).strip()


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
    confidence = "medium" if hits >= 2 and not (positive and negative) else "low"
    symbols = []
    for symbol in watchlist_symbols or []:
        candidate = _normalize(symbol)
        if candidate and re.search(rf"(?<![\w]){re.escape(candidate)}(?![\w])", body):
            symbols.append(candidate)
    source_type = item.get("source_type", "")
    if source_type == "codal":
        source_label = "official_codal_document"
    elif source_type == "supervisor":
        source_label = "official_supervisor_message"
    else:
        source_label = "unverified_source_type"
    return {
        "source_label": source_label,
        "source_status": "published_by_official_source" if source_label.startswith("official_") else "unverified",
        "tone": tone,
        "tone_confidence": confidence,
        "positive_phrases": positive,
        "negative_phrases": negative,
        "context_dependent_phrases": ambiguous,
        "mentioned_watchlist_symbols": symbols,
        "economic_impact": "unknown_requires_company_financial_context",
        "trade_signal": False,
        "note": "این برچسب فقط لحن متن را نشان می‌دهد؛ اثر اقتصادی و جهت قیمت بدون بررسی صورت‌های مالی، شرایط شرکت و واکنش بازار قابل نتیجه‌گیری نیست.",
    }
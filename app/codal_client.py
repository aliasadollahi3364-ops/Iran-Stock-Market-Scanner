"""Conservative, paced read-only Codal filing and statement retrieval."""
from __future__ import annotations

import json
import re
import threading
import time
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlparse

import requests

SEARCH_URL = "https://search.codal.ir/api/search/v2/q"
EXCEL_BASE = "https://excel.codal.ir/service/Excel/GetAll"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; IranStockHunter/1.0; read-only)",
    "Accept": "application/json",
}
_ALLOWED = {"search.codal.ir", "excel.codal.ir", "www.codal.ir"}
_request_lock = threading.Lock()
_last_request = 0.0


class CodalError(RuntimeError):
    pass


def _paced_get(url: str, timeout: int = 18) -> requests.Response:
    global _last_request
    parsed = urlparse(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in _ALLOWED:
        raise CodalError("Codal URL host is not allowlisted")
    with _request_lock:
        wait = 3.0 - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            response = requests.get(
                url, headers=HEADERS, timeout=timeout, allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise CodalError(f"Codal connection failed: {type(exc).__name__}") from exc
        _last_request = time.monotonic()
    if 300 <= response.status_code < 400:
        raise CodalError("Codal redirect rejected by safety policy")
    if response.status_code == 429:
        raise CodalError("Codal rate limit (429); stop requests and retry later")
    try:
        response.raise_for_status()
    except requests.RequestException as exc:
        raise CodalError(f"Codal HTTP status {response.status_code}") from exc
    if len(response.content) > 5_000_000:
        raise CodalError("Codal response exceeded 5 MB safety limit")
    return response


def _norm(value: str) -> str:
    value = str(value or "").replace("ي", "ی").replace("ك", "ک")
    value = value.replace("\u200c", " ").replace("ـ", " ")
    return re.sub(r"\s+", " ", value).strip()


def search_latest_statement(symbol: str) -> dict:
    symbol = _norm(symbol)
    if not symbol or len(symbol) > 32:
        raise ValueError("نماد نامعتبر است")
    params = (
        f"Symbol={quote(symbol)}&Category=1&Length=-1&PageNumber=1"
        "&Mains=true&Childs=false&CompanyState=-1"
    )
    response = _paced_get(f"{SEARCH_URL}?{params}")
    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise CodalError("Codal search returned invalid JSON") from exc
    letters = payload.get("Letters", []) if isinstance(payload, dict) else []
    candidates = []
    for letter in letters if isinstance(letters, list) else []:
        if not isinstance(letter, dict):
            continue
        title = _norm(letter.get("Title", ""))
        if "صورت" not in title or "مالی" not in title:
            continue
        if not letter.get("HasExcel"):
            continue
        if _norm(letter.get("Symbol", "")) != symbol:
            continue
        candidates.append(letter)
    if not candidates:
        return {"status": "not_found", "symbol": symbol}
    candidates.sort(key=lambda item: str(item.get("PublishDateTime", "")), reverse=True)
    letter = candidates[0]
    title = _norm(letter.get("Title", ""))
    report_url = urljoin("https://www.codal.ir", str(letter.get("Url", "")))
    parsed = urlparse(report_url)
    if parsed.scheme != "https" or parsed.hostname not in {"codal.ir", "www.codal.ir"}:
        raise CodalError("Codal report URL failed host validation")
    serial_match = re.search(r"LetterSerial=([^&]+)", report_url, re.IGNORECASE)
    if not serial_match:
        raise CodalError("Codal filing did not contain a valid LetterSerial")
    serial = serial_match.group(1)
    return {
        "status": "found",
        "symbol": symbol,
        "company_name": _norm(letter.get("CompanyName", "")),
        "title": title,
        "tracing_no": str(letter.get("TracingNo", "")),
        "published_at": str(letter.get("PublishDateTime", "")),
        "period_end_raw": str(letter.get("YearEndToDate", "")),
        "letter_serial": serial,
        "report_url": report_url,
        "excel_base_url": f"{EXCEL_BASE}/{serial}",
        "audited": "حسابرسی شده" in title and "حسابرسی نشده" not in title,
        "consolidated": "تلفیقی" in title,
    }


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "tr":
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(_norm(" ".join(self._cell)))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
            self._cell = None


def _parse_amount(text: str) -> float | None:
    value = _norm(text).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    value = value.replace(",", "").replace("٬", "").replace(" ", "")
    if not value or value in {"-", "—", "–"}:
        return None
    negative = value.startswith("(") and value.endswith(")")
    if negative:
        value = value[1:-1]
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", value):
        return None
    number = float(value)
    return -abs(number) if negative else number


FIELD_LABELS = {
    "revenue": ("درآمدهای عملیاتی", "درآمد عملیاتی"),
    "gross_profit": ("سود ناخالص", "سود (زیان) ناخالص"),
    "operating_profit": ("سود عملیاتی", "سود (زیان) عملیاتی"),
    "net_profit": ("سود خالص", "سود (زیان) خالص"),
    "total_assets": ("جمع دارایی ها", "جمع دارایی‌ها"),
    "total_liabilities": ("جمع بدهی ها", "جمع بدهی‌ها"),
    "equity": ("جمع حقوق مالکانه", "جمع حقوق صاحبان سهام"),
    "operating_cash_flow": (
        "خالص جریان های نقدی حاصل از فعالیت های عملیاتی",
        "خالص جریان نقدی حاصل از فعالیت های عملیاتی",
    ),
}


def _extract_fields(html: str, sheet: int) -> dict:
    parser = _TableParser()
    parser.feed(html)
    found = {}
    for row in parser.rows:
        if len(row) < 2:
            continue
        label_index = next((index for index, cell in enumerate(row[:-1]) if any(_norm(candidate) in _norm(cell) for candidate in [candidate for candidates in FIELD_LABELS.values() for candidate in candidates])), None)
        if label_index is None:
            continue
        label = _norm(row[label_index])
        for field, labels in FIELD_LABELS.items():
            if field in found or not any(_norm(candidate) in label for candidate in labels):
                continue
            numbers = [_parse_amount(cell) for cell in row[label_index + 1:]]
            numbers = [number for number in numbers if number is not None]
            if numbers:
                found[field] = numbers[0]
    return found


def _jalali_to_gregorian(value: str) -> str | None:
    digits = _norm(value).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    match = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", digits)
    if not match:
        return None
    jy, jm, jd = map(int, match.groups())
    if not (1200 <= jy <= 1500 and 1 <= jm <= 12 and 1 <= jd <= 31):
        return None
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33 + 3) // 4) + jd
    days += (jm - 1) * 31 if jm <= 6 else 186 + (jm - 7) * 30
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        gy += 100 * ((days - 1) // 36524)
        days = (days - 1) % 36524
        if days >= 365:
            gy += days // 365
            days %= 365
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    month_days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 1
    while gm <= 12 and gd > month_days[gm - 1]:
        gd -= month_days[gm - 1]
        gm += 1
    if gm > 12:
        return None
    return f"{gy:04d}-{gm:02d}-{gd:02d}"


def _detect_unit(html_documents: list[str]) -> str:
    text = _norm(" ".join(html_documents))
    if "میلیون ریال" in text:
        return "million_rial"
    if "هزار ریال" in text:
        return "thousand_rial"
    if re.search(r"(?:مبالغ|ارقام|واحد) به ریال", text):
        return "rial"
    return "unknown_from_report_html"


def fetch_latest_normalized_statement(symbol: str) -> dict:
    filing = search_latest_statement(symbol)
    if filing["status"] != "found":
        return filing
    values = {}
    html_documents = []
    for sheet, fields in (
        (0, {"total_assets", "total_liabilities", "equity"}),
        (2, {"revenue", "gross_profit", "operating_profit", "net_profit"}),
        (4, {"operating_cash_flow"}),
    ):
        url = f"{filing['excel_base_url']}/{sheet}"
        response = _paced_get(url)
        content_type = response.headers.get("Content-Type", "").lower()
        if "html" not in content_type and not response.text.lstrip().lower().startswith(("<!doctype", "<html", "<table")):
            continue
        html_documents.append(response.text)
        extracted = _extract_fields(response.text, sheet)
        for key in fields:
            if key in extracted:
                values[key] = extracted[key]
    required = set(FIELD_LABELS)
    missing = sorted(required - set(values))
    unit = _detect_unit(html_documents)
    period_end = _jalali_to_gregorian(filing.get("period_end_raw", "") or filing.get("title", ""))
    if missing:
        return {
            **{key: value for key, value in filing.items() if key != "letter_serial"},
            "status": "statement_incomplete",
            "missing_fields": missing,
            "extracted_fields": sorted(values),
            "source_url": filing["report_url"],
            "period_end": period_end,
            "unit": unit,
            "note": "ساختار جدول‌های کدال کامل استخراج نشد؛ هیچ امتیاز بنیادی تولید نشد.",
        }
    return {
        **{key: value for key, value in filing.items() if key != "letter_serial"},
        "status": "statement_extracted",
        "financials": values,
        "source_url": filing["report_url"],
        "period_end": period_end,
        "currency": "IRR",
        "unit": unit,
        "statement_basis": "consolidated" if filing["consolidated"] else "separate",
        "note": "اگر تاریخ پایان دوره یا واحد پول از گزارش رسمی قابل تشخیص نباشد، امتیاز بنیادی محاسبه نمی‌شود.",
    }

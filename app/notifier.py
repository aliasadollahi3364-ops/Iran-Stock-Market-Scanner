import logging
import urllib.parse
import urllib.request
from app.config import get_settings

logger = logging.getLogger(__name__)


def send_telegram(message: str) -> bool:
    settings = get_settings()
    if not settings.telegram_enabled:
        logger.info("Telegram notifications disabled.")
        return False
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.warning("Telegram enabled but credentials are missing.")
        return False

    url = (
        "https://api.telegram.org/bot"
        + settings.telegram_bot_token
        + "/sendMessage"
    )
    payload = urllib.parse.urlencode(
        {"chat_id": settings.telegram_chat_id, "text": message}
    ).encode()
    request = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return 200 <= response.status < 300
    except Exception:
        logger.exception("Telegram notification failed.")
        return False



def _telegram_api(method: str, payload: dict, timeout: int = 35) -> dict:
    import json
    settings = get_settings()
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/{method}"
    body = urllib.parse.urlencode(payload).encode()
    request = urllib.request.Request(url, data=body, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _format_demo_panel() -> str:
    from app.storage import get_demo_account, get_open_signals, get_watchlist
    account = get_demo_account()
    watchlist = get_watchlist()
    signals = get_open_signals()
    invested = sum(
        int(round(p["quantity"] * p["average_price_rial"] / 10))
        for p in account["positions"]
    )
    lines = [
        "📊 پنل حساب دمو شکارچی بورس",
        f"سرمایه اولیه: {account['initial_balance_toman']:,} تومان",
        f"موجودی نقد: {account['cash_balance_toman']:,} تومان",
        f"بهای تمام‌شده سهام: {invested:,} تومان",
        f"تعداد سهام موجود: {len(account['positions'])}",
        f"سیگنال‌های باز: {len(signals)}",
    ]
    if account["positions"]:
        lines.append("\n📦 دارایی‌های حساب:")
        for position in account["positions"][:20]:
            lines.append(
                f"• {position['symbol']}: {position['quantity']:,} سهم | "
                f"میانگین {position['average_price_rial']:,.0f} ریال | "
                f"{'بلندمدت' if position['horizon'] == 'long_term' else 'کوتاه‌مدت'}"
            )
    lines.extend([
        "",
        "ℹ️ سود و زیان لحظه‌ای پس از اتصال قیمت معتبر نمایش داده می‌شود.",
        "معامله واقعی: غیرفعال",
    ])
    return "\n".join(lines)


def _format_watchlist() -> str:
    from app.storage import get_watchlist
    from app.selection_queue import get_selection_cycle
    from app.selection import rank_by_horizon

    manual_items = get_watchlist()
    state = get_selection_cycle()
    candidates = []
    for item in state.get("items", []):
        result = item.get("result")
        if not isinstance(result, dict) or result.get("data_validated") is not True:
            continue
        for score in result.get("horizon_scores", []):
            if not isinstance(score, dict) or score.get("status") != "complete_score":
                continue
            candidates.append({
                "symbol": result.get("symbol"),
                "name": result.get("name"),
                "instrument_type": "common_stock",
                "data_validated": True,
                "horizon": score.get("horizon"),
                "score": score.get("score"),
                "reasons": score.get("reasons"),
            })

    rankings = rank_by_horizon(candidates, limit=50)
    selected_by_symbol = {}
    for horizon in ("short_term", "long_term"):
        for item in rankings.get(horizon, []):
            row = selected_by_symbol.setdefault(item["symbol"], {
                "name": item.get("name") or item["symbol"],
                "scores": {},
            })
            row["scores"][horizon] = item["score"]

    lines = ["📌 فهرست سهام شکارچی بورس"]
    if selected_by_symbol:
        ordered = sorted(
            selected_by_symbol.items(),
            key=lambda pair: (-max(pair[1]["scores"].values()), pair[0]),
        )
        lines.append(f"🏆 انتخاب خودکار معتبر: {len(ordered)} نماد")
        for symbol, row in ordered[:50]:
            short_score = row["scores"].get("short_term")
            long_score = row["scores"].get("long_term")
            parts = []
            if short_score is not None:
                parts.append(f"کوتاه‌مدت {short_score:g}")
            if long_score is not None:
                parts.append(f"بلندمدت {long_score:g}")
            lines.append(f"• {symbol} | {row['name']} | {'؛ '.join(parts)}")
    else:
        status = state.get("status", "not_initialized")
        completed = state.get("completed_candidates", 0)
        total = state.get("total_candidates", 0)
        if status in ("queued", "running"):
            lines.append(
                f"⏳ انتخاب خودکار در حال بررسی است: {completed} از {total} نماد تکمیل شده؛ "
                "هنوز امتیاز نهایی معتبر ثبت نشده است."
            )
        else:
            lines.append(
                "هنوز رتبه‌بندی خودکارِ معتبر ثبت نشده است؛ "
                "فهرست اولیه نقدشوندگی به‌عنوان سهام برتر نمایش داده نمی‌شود."
            )

    if manual_items:
        lines.append(f"\n📋 فهرست دستی: {len(manual_items)} نماد")
        for item in manual_items[:50]:
            lines.append(
                f"• {item['symbol']} | {item['name']} | امتیاز: {item['score']}/100 | وضعیت: {item['status']}"
            )
    elif not selected_by_symbol:
        lines.append("\nفهرست دستی هم فعلاً خالی است.")

    return "\n".join(lines)[:3900]

def _format_open_signals() -> str:
    from app.storage import get_open_signals
    items = get_open_signals()
    if not items:
        return "🔔 سیگنال باز: ۰\nهنوز سیگنال معتبری تولید نشده است."
    lines = [f"🔔 سیگنال‌های باز: {len(items)}"]
    for item in items[:20]:
        lines.extend([
            f"\n#{item['id']} {item['symbol']} - {item['name']}",
            f"ورود: {item['entry_price_rial']:,.0f} ریال",
            f"حد ضرر: {item['stop_loss_rial']:,.0f} ریال",
            f"تارگت ۱: {item['target1_rial']:,.0f} ({'✅' if item['target1_hit'] else '⏳'})",
            f"تارگت ۲: {item['target2_rial']:,.0f} ({'✅' if item['target2_hit'] else '⏳'})",
            f"تارگت ۳: {item['target3_rial']:,.0f} ({'✅' if item['target3_hit'] else '⏳'})",
            f"زمان ثبت: {item['created_at']}",
        ])
    return "\n".join(lines)


def _format_news() -> str:
    from app.official_news import get_recent_official_news
    items = get_recent_official_news(limit=10)["items"]
    if not items:
        return "📰 هنوز خبری از منابع پیکربندی‌شده دریافت نشده است."
    source_labels = {
        "official_codal_document": "رسمی کدال",
        "official_supervisor_message": "رسمی پیام ناظر",
        "media_report_not_official": "گزارش رسانه‌ای؛ غیررسمی",
        "unverified_source_type": "منبع تأییدنشده",
    }
    tone_labels = {
        "positive_wording": "عبارات مثبت",
        "negative_wording": "عبارات منفی",
        "mixed": "متن مختلط",
        "neutral_or_context_dependent": "نیازمند زمینه",
        "unclear": "نامشخص",
    }
    lines = [f"📰 آخرین خبرها ({len(items)} مورد):"]
    for item in items[:8]:
        analysis = item.get("analysis", {})
        source = source_labels.get(analysis.get("source_label"), "منبع نامشخص")
        publisher = analysis.get("publisher", "")
        if publisher:
            source = f"{publisher} | {source}"
        tone = tone_labels.get(analysis.get("tone"), "نامشخص")
        status = analysis.get("source_status", "")
        if status == "unconfirmed_claim_reported_by_media":
            source = "⚠️ ادعای تأییدنشده در رسانه"
        symbols = ",".join(analysis.get("mentioned_watchlist_symbols", []))
        categories = ",".join(analysis.get("event_categories", [])[:3])
        lines.extend([
            "",
            f"• {item.get('title', '')[:220]}",
            f"منبع: {source} | ارزیابی متن: {tone}",
        ])
        if symbols:
            lines.append(f"نمادهای منطبق با واچ‌لیست: {symbols}")
        if categories:
            lines.append(f"موضوع: {categories}")
        if item.get("link"):
            lines.append(str(item["link"])[:300])
    lines.append("\nیادآوری: خبر رسانه‌ای اطلاعیه رسمی نیست؛ هیچ خبر به‌تنهایی سیگنال خرید یا فروش ایجاد نمی‌کند.")
    return "\n".join(lines)[:3900]


def _format_fundamentals(symbol: str) -> str:
    from app.codal_client import CodalError, fetch_latest_normalized_statement
    from app.fundamentals import analyze_fundamentals
    try:
        result = fetch_latest_normalized_statement(symbol)
    except (CodalError, ValueError) as exc:
        return f"⚠️ دریافت کدال برای {symbol} ناموفق بود: {str(exc)[:250]}"
    if result.get("status") != "statement_extracted":
        missing = ",".join(result.get("missing_fields", []))
        return (
            f"📑 تحلیل بنیادی {symbol}: داده کامل استخراج نشد.\n"
            f"وضعیت: {result.get('status', 'نامشخص')}\n"
            f"اقلام ناقص: {missing or 'نامشخص'}\n"
            "امتیاز صادر نشد؛ معامله واقعی و سیگنال خودکار غیرفعال است."
        )
    if not result.get("period_end") or "unknown" in str(result.get("unit", "")).lower():
        return (
            f"📑 گزارش کدال {symbol} دریافت شد، اما تاریخ دوره یا واحد مالی قابل تأیید نیست؛ "
            "امتیاز بنیادی صادر نشد."
        )
    analysis = analyze_fundamentals({
        "period_end": result["period_end"],
        **result["financials"],
        "source_url": result["source_url"],
        "currency": result["currency"],
        "unit": result["unit"],
        "statement_basis": result["statement_basis"],
    })
    if analysis.get("status") != "analyzed":
        return f"📑 تحلیل بنیادی {symbol}: امتیاز صادر نشد ({analysis.get('status')})."
    profitability = analysis["profitability"]
    leverage = analysis["leverage"]
    return "\n".join([
        f"📑 بررسی بنیادی {symbol}",
        f"دوره: {result['period_end']} | {'حسابرسی‌شده' if result.get('audited') else 'حسابرسی‌نشده/نامشخص'}",
        f"حاشیه سود ناخالص: {profitability['gross_margin']}",
        f"حاشیه سود عملیاتی: {profitability['operating_margin']}",
        f"حاشیه سود خالص: {profitability['net_margin']}",
        f"بدهی به دارایی: {leverage['debt_to_assets']}",
        f"جریان نقد عملیاتی مثبت: {'بله' if analysis['cash_flow']['positive'] else 'خیر'}",
        f"امتیاز غربالگری بنیادی: {analysis['score']}/100",
        "این امتیاز به‌تنهایی سیگنال خرید یا فروش نیست.",
        result.get("source_url", ""),
    ])[:3900]


def _handle_telegram_command(text: str) -> str | None:
    command = text.strip().split()[0].split("@")[0].lower() if text.strip() else ""
    if command in ("/start", "/help"):
        return (
            "🤖 پنل شکارچی بورس آماده است.\n"
            "/panel - خلاصه حساب دمو\n"
            "/account - موجودی و دارایی‌ها\n"
            "/watchlist - سهام انتخاب‌شده\n"
            "/signals - تعداد و جزئیات سیگنال‌های باز\n"
            "/news - آخرین خبرهای رسمی و رسانه‌ای\n"
            "/fundamentals نماد - بررسی بنیادی آخرین صورت مالی کدال"
        )
    if command in ("/panel", "/account"):
        return _format_demo_panel()
    if command == "/watchlist":
        return _format_watchlist()
    if command == "/signals":
        return _format_open_signals()
    if command == "/news":
        return _format_news()
    if command == "/fundamentals":
        parts = text.strip().split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            return "نماد را وارد کنید؛ نمونه: /fundamentals فولاد"
        return _format_fundamentals(parts[1].strip())
    return None


_listener_started = False


def start_telegram_command_listener() -> None:
    """Start a chat-restricted long-poll listener for read-only panel commands."""
    global _listener_started
    import threading
    settings = get_settings()
    if not settings.telegram_enabled or not settings.telegram_bot_token or not settings.telegram_chat_id:
        return
    if _listener_started:
        return
    _listener_started = True

    def poll() -> None:
        offset = None
        while True:
            try:
                payload = {"timeout": 25, "allowed_updates": '["message"]'}
                if offset is not None:
                    payload["offset"] = offset
                result = _telegram_api("getUpdates", payload, timeout=35)
                for update in result.get("result", []):
                    offset = max(offset or 0, int(update.get("update_id", 0)) + 1)
                    message = update.get("message") or {}
                    chat_id = str((message.get("chat") or {}).get("id", ""))
                    if chat_id != str(settings.telegram_chat_id):
                        continue
                    reply = _handle_telegram_command((message.get("text") or ""))
                    if reply:
                        send_telegram(reply)
            except Exception:
                logger.exception("Telegram command listener encountered an error.")
                time.sleep(5)

    import time
    threading.Thread(target=poll, name="telegram-panel-listener", daemon=True).start()



def notify_signal_events(events: list[dict]) -> None:
    """Send one Telegram alert per newly confirmed target/stop milestone."""
    labels = {
        "target1": "تارگت ۱",
        "target2": "تارگت ۲",
        "target3": "تارگت ۳",
        "stop_loss": "حد ضرر",
    }
    for event in events:
        label = labels.get(event.get("event"), "تغییر وضعیت")
        price = event.get("target_rial", event.get("price_rial", 0))
        emoji = "🎯" if event.get("event", "").startswith("target") else "🛑"
        send_telegram(
            f"{emoji} هشدار شکارچی بورس\n"
            f"نماد: {event.get('symbol', '-') }\n"
            f"وضعیت: برخورد به {label}\n"
            f"قیمت تأییدشده: {price:,.0f} ریال\n"
            f"شماره سیگنال: {event.get('signal_id', '-')}"
        )

from fastapi import FastAPI
from app.config import get_settings
from app.storage import initialize
from app.scanner import run_scan
from app.notifier import send_telegram

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")


@app.on_event("startup")
def startup() -> None:
    initialize()
    if settings.telegram_enabled:
        send_telegram(
            "✅ شکارچی بورس ایران اجرا شد.\n"
            "حالت: آزمایشی؛ معامله واقعی غیرفعال است.\n"
            "اتصال تلگرام بررسی شد. اتصال داده زنده هنوز جداگانه باید فعال و اعتبارسنجی شود."
        )


@app.get("/")
def root() -> dict:
    return {
        "name": settings.app_name,
        "environment": settings.app_env,
        "mode": "demo",
        "live_data_enabled": settings.live_data_enabled,
        "trading_enabled": False,
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/status")
def status() -> dict:
    return {
        "environment": settings.app_env,
        "live_data_enabled": settings.live_data_enabled,
        "telegram_enabled": settings.telegram_enabled,
        "scan_interval_minutes": settings.scan_interval_minutes,
        "news_interval_minutes": settings.news_interval_minutes,
        "trading_enabled": False,
        "scanner": run_scan(),
    }

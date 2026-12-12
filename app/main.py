from fastapi import FastAPI, HTTPException
from app.config import get_settings
from app.storage import initialize
from app.scanner import run_scan
from app.notifier import send_telegram
from app.providers.tsetmc import TsetmcProvider, TsetmcError

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.2.0")


@app.on_event("startup")
def startup() -> None:
    initialize()
    if settings.telegram_enabled:
        send_telegram(
            "✅ شکارچی بورس ایران اجرا شد.\\n"
            "حالت: آزمایشی؛ معامله واقعی غیرفعال است.\\n"
            "اتصال تلگرام بررسی شد؛ داده بازار هنوز باید آزمایش شود."
        )


@app.get("/")
def root() -> dict:
    return {
        "name": settings.app_name,
        "environment": settings.app_env,
        "mode": "demo",
        "live_data_enabled": settings.live_data_enabled,
        "tsetmc_enabled": settings.tsetmc_enabled,
        "trading_enabled": False,
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/data-check")
def data_check() -> dict:
    if not settings.tsetmc_enabled:
        raise HTTPException(
            status_code=503,
            detail="TSETMC provider is disabled. Set TSETMC_ENABLED=true after deployment.",
        )
    try:
        symbols = TsetmcProvider().get_symbols()
    except TsetmcError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    sample = [
        {
            "symbol": item["symbol"],
            "name": item["name"],
            "last_price_rial": item["last_price_rial"],
            "volume": item["volume"],
        }
        for item in symbols[:5]
    ]
    return {
        "status": "connected",
        "source": "TSETMC",
        "symbols_validated": len(symbols),
        "sample": sample,
        "intraday_15m_candles": "not_connected_yet",
        "signals_created": 0,
        "trading_enabled": False,
        "note": "Market-watch data only; no 15-minute candles or trading signals are generated yet.",
    }


@app.get("/status")
def status() -> dict:
    return {
        "environment": settings.app_env,
        "live_data_enabled": settings.live_data_enabled,
        "tsetmc_enabled": settings.tsetmc_enabled,
        "telegram_enabled": settings.telegram_enabled,
        "scan_interval_minutes": settings.scan_interval_minutes,
        "news_interval_minutes": settings.news_interval_minutes,
        "trading_enabled": False,
        "scanner": run_scan(),
    }

import asyncio
import logging
import uuid
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from app.config import get_settings
from app.storage import (
    initialize, get_demo_account, execute_paper_trade, PaperTradeError,
    get_watchlist, get_open_signals, add_watchlist_symbol,
)
from app.scanner import run_scan
from app.notifier import send_telegram, start_telegram_command_listener
from app.providers.tsetmc import TsetmcProvider, TsetmcError
from app.timeframes import build_weekly_candles
from app.order_blocks import analyze_multi_timeframe_order_blocks, analyze_15m_order_block_entry
from app.technical_analysis import analyze_ohlcv, analyze_daily_range_breakout, analyze_15m_retest_confirmation
from app.flow_analysis import analyze_investor_flow
from app.scoring import combine_partial_scores
from app.selection import score_short_term_setup, build_liquidity_candidate_pool, rank_by_horizon
from app.selection_queue import initialize_selection_queue, start_selection_cycle, get_selection_cycle
from app.selection_worker import process_selection_batch
from app.selection_scheduler import selection_scheduler_loop
from app.news_scheduler import official_news_scheduler_loop
from app.official_news import get_recent_official_news, poll_configured_official_feeds
from app.fundamentals import analyze_fundamentals
from app.codal_client import fetch_latest_normalized_statement, CodalError

logger = logging.getLogger(__name__)

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.4.0")
selection_scheduler_task: asyncio.Task | None = None
official_news_scheduler_task: asyncio.Task | None = None
short_term_jobs: dict[str, dict] = {}
short_term_job_tasks: dict[str, asyncio.Task] = {}


class WatchlistRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    name: str = Field(default="", max_length=160)
    score: int = Field(default=0, ge=0, le=100)


class PaperTradeRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    name: str = Field(default="", max_length=160)
    side: str
    quantity: int = Field(gt=0, le=10_000_000)
    price_rial: float = Field(gt=0)
    horizon: str = "long_term"
    tranche: int | None = None


@app.on_event("startup")
def startup() -> None:
    global selection_scheduler_task, official_news_scheduler_task
    initialize()
    initialize_selection_queue()
    selection_scheduler_task = asyncio.create_task(selection_scheduler_loop())
    official_news_scheduler_task = asyncio.create_task(official_news_scheduler_loop())
    if settings.telegram_enabled:
        start_telegram_command_listener()
        send_telegram(
            "✅ شکارچی بورس ایران اجرا شد.\n"
            "حالت: آزمایشی؛ معامله واقعی غیرفعال است.\n"
            "حساب دمو با سرمایه مجازی ۲۰ میلیون تومان آماده است."
        )


@app.on_event("shutdown")
async def shutdown() -> None:
    global selection_scheduler_task, official_news_scheduler_task
    if official_news_scheduler_task is not None:
        official_news_scheduler_task.cancel()
        try:
            await official_news_scheduler_task
        except asyncio.CancelledError:
            pass
        official_news_scheduler_task = None
    if selection_scheduler_task is not None:
        selection_scheduler_task.cancel()
        try:
            await selection_scheduler_task
        except asyncio.CancelledError:
            pass
        selection_scheduler_task = None


@app.get("/")
def root() -> dict:
    return {
        "name": settings.app_name,
        "environment": settings.app_env,
        "mode": "demo",
        "live_data_enabled": settings.live_data_enabled,
        "tsetmc_enabled": settings.tsetmc_enabled,
        "trading_enabled": False,
        "paper_account_enabled": True,
        "paper_initial_balance_toman": 20000000,
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/demo-account")
def demo_account() -> dict:
    try:
        return get_demo_account()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/watchlist")
def watchlist() -> dict:
    items = get_watchlist()
    return {"count": len(items), "items": items}


@app.post("/watchlist")
def save_watchlist_symbol(request: WatchlistRequest) -> dict:
    try:
        return add_watchlist_symbol(request.symbol, request.name, request.score)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/news")
def official_news(limit: int = 50) -> dict:
    """Read-only latest official disclosures and Persian media reports."""
    try:
        return get_recent_official_news(limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/news/poll")
def poll_official_news() -> dict:
    """Manually poll configured official and allowlisted media feeds."""
    if not settings.codal_rss_url and not settings.supervisor_rss_url and not settings.media_rss_urls:
        raise HTTPException(status_code=503, detail="No RSS feed URLs are configured")
    return poll_configured_official_feeds()

@app.get("/fundamentals/codal-check")
def fundamentals_codal_check(symbol: str) -> dict:
    """Read-only diagnostic: find latest Codal statement and extract only recognized table values."""
    try:
        result = fetch_latest_normalized_statement(symbol)
        if result.get("status") != "statement_extracted":
            return {**result, "fundamentals_score": None, "trade_signal": False}
        if not result.get("period_end") or "unknown" in str(result.get("unit", "")).lower():
            return {
                **result,
                "fundamentals_status": "insufficient_period_or_unit_metadata",
                "fundamentals_score": None,
                "trade_signal": False,
            }
        financials = result["financials"]
        analysis_input = {
            "period_end": result.get("period_end", ""),
            **financials,
            "source_url": result.get("source_url", ""),
            "currency": result.get("currency", ""),
            "unit": result.get("unit", "unknown"),
            "statement_basis": result.get("statement_basis", ""),
        }
        analysis = analyze_fundamentals(analysis_input)
        return {**result, "fundamentals": analysis, "trade_signal": False}
    except (ValueError, CodalError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

@app.post("/fundamentals/analyze")
def fundamentals_analyze(payload: dict) -> dict:
    """Reject client-asserted financial provenance; only server-fetched Codal data can be scored."""
    raise HTTPException(
        status_code=403,
        detail=(
            "Client-supplied financial values cannot be verified. "
            "Use /fundamentals/codal-check for read-only server-side Codal retrieval."
        ),
    )

@app.get("/signals")
def signals() -> dict:
    items = get_open_signals()
    return {
        "count": len(items),
        "items": items,
        "note": "Signals remain empty until validated candle data and the signal engine are enabled.",
    }


@app.post("/demo-trade")
def demo_trade(request: PaperTradeRequest) -> dict:
    """Record a virtual trade only. This endpoint has no broker integration."""
    try:
        return execute_paper_trade(
            symbol=request.symbol,
            name=request.name,
            side=request.side,
            quantity=request.quantity,
            price_rial=request.price_rial,
            horizon=request.horizon,
            tranche=request.tranche,
        )
    except PaperTradeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/long-term-plan")
def long_term_plan() -> dict:
    return {
        "status": "framework_only",
        "investment_horizon": "6_to_18_months",
        "market_data_required": [
            "validated_daily_and_weekly_ohlcv",
            "company_fundamentals",
            "codal_disclosures",
            "official_supervisor_messages",
        ],
        "entry_method": {
            "tranches": 2,
            "first_tranche_percent": 50,
            "second_tranche_percent": 50,
            "second_tranche_condition": (
                "Only after weekly trend confirmation and a valid retest; "
                "do not add if the investment thesis is invalidated."
            ),
        },
        "risk_controls": {
            "max_planned_position_percent_of_demo_equity": 20,
            "max_position_cost_toman": 4000000,
            "diversification": "Do not concentrate the full demo balance in one symbol.",
            "no_automatic_purchase": True,
        },
        "signals_enabled": False,
        "note": (
            "This is a planning framework, not a live stock recommendation. "
            "No long-term picks are issued until daily/weekly prices, fundamentals, "
            "and official news are validated."
        ),
    }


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



@app.get("/universe-check")
def universe_check() -> dict:
    """Read-only count of TSETMC instruments classified by explicit yVal code."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    try:
        symbols = TsetmcProvider().get_symbols()
    except TsetmcError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    counts = {
        "common_stock": 0,
        "fund_unit": 0,
        "other_instrument": 0,
        "unclassified": 0,
    }
    for item in symbols:
        kind = item.get("instrument_type", "unclassified")
        counts[kind if kind in counts else "unclassified"] += 1

    common_samples = [
        {
            "symbol": item["symbol"],
            "name": item["name"],
            "asset_type_code": item.get("asset_type_code"),
            "last_price_rial": item["last_price_rial"],
            "volume": item["volume"],
        }
        for item in symbols
        if item.get("instrument_type") == "common_stock"
    ][:10]
    return {
        "status": "read_only",
        "source": "TSETMC",
        "total_instruments": len(symbols),
        "counts": counts,
        "common_stock_sample": common_samples,
        "selection_ready": counts["common_stock"] > 0,
        "note": (
            "Only explicit yVal=300, 303, and 309 rows are classified as common stocks. "
            "Missing or unknown asset codes are excluded; no name-based guessing."
        ),
    }


@app.get("/selection-candidates-check")
def selection_candidates_check(limit: int = 50) -> dict:
    """Read-only liquidity prefilter for the common-stock universe; not final stock selection."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 1 <= limit <= 50:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 50")
    try:
        symbols = TsetmcProvider().get_symbols()
        result = build_liquidity_candidate_pool(symbols, limit=limit)
        return {
            **result,
            "source": "TSETMC market watch",
            "total_marketwatch_rows": len(symbols),
            "signals_created": 0,
            "trading_enabled": False,
        }
    except TsetmcError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

@app.get("/daily-check")
def daily_check(
    symbol: str,
    limit: int = 260,
) -> dict:
    """Read-only diagnostic for real daily OHLCV history of one common stock."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    try:
        return TsetmcProvider().get_daily_candles(symbol=symbol, limit=limit)
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if (
            "Invalid" in message or "limit" in message
        ) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/weekly-check")
def weekly_check(
    symbol: str,
    limit: int = 520,
) -> dict:
    """Read-only weekly OHLCV diagnostic aggregated from real daily TSETMC data."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    try:
        daily = TsetmcProvider().get_daily_candles(symbol=symbol, limit=limit)
        weekly = build_weekly_candles(daily["candles"])
        if not weekly:
            raise TsetmcError("No valid weekly candles could be aggregated")
        return {
            "status": "connected",
            "source": "TSETMC daily candles aggregated to Iranian trading weeks",
            "symbol": daily["symbol"],
            "name": daily["name"],
            "daily_candles_count": len(daily["candles"]),
            "weekly_candles_count": len(weekly),
            "first_week": weekly[0]["week_start"],
            "last_week": weekly[-1]["week_start"],
            "candles": weekly,
            "signals_created": 0,
            "trading_enabled": False,
            "note": "Weeks start on Saturday. The last week may be incomplete; only returned daily sessions are included.",
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if ("Invalid" in message or "limit" in message) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/technical-check")
def technical_check(
    symbol: str,
    horizon: str = "long_term",
) -> dict:
    """Read-only OHLCV technical subscore; short-term waits for historical 15m feed."""
    if horizon not in ("short_term", "long_term"):
        raise HTTPException(status_code=400, detail="horizon must be short_term or long_term")
    if horizon == "short_term":
        raise HTTPException(
            status_code=503,
            detail="Validated historical 15-minute candle history is not available yet; no short-term score was generated.",
        )
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    try:
        daily = TsetmcProvider().get_daily_candles(symbol=symbol, limit=520)
        weekly = build_weekly_candles(daily["candles"])
        result = analyze_ohlcv(weekly)
        return {
            **result,
            "symbol": daily["symbol"],
            "name": daily["name"],
            "horizon": horizon,
            "timeframe": "weekly",
            "source": "TSETMC daily OHLCV aggregated to weekly",
            "signals_created": 0,
            "trading_enabled": False,
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if ("Invalid" in message or "limit" in message) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/daily-range-check")
def daily_range_check(symbol: str, lookback: int = 20) -> dict:
    """Read-only D1 range breakout and retest diagnostic."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 10 <= lookback <= 60:
        raise HTTPException(status_code=400, detail="lookback must be between 10 and 60")
    try:
        daily = TsetmcProvider().get_daily_candles(symbol=symbol, limit=260)
        result = analyze_daily_range_breakout(daily["candles"], lookback)
        return {
            **result,
            "symbol": daily["symbol"],
            "name": daily["name"],
            "timeframe": "D1",
            "source": "TSETMC real daily OHLCV",
            "signals_created": 0,
            "trading_enabled": False,
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if ("Invalid" in message or "limit" in message) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


def _compute_short_term_entry_check(symbol: str, intraday_sessions: int) -> dict:
    """Run the read-only TSETMC analysis outside the HTTP request lifecycle."""
    data = TsetmcProvider().get_short_term_timeframes(symbol, intraday_sessions)
    four_hour = analyze_multi_timeframe_order_blocks(data["four_hour"]["candles"])
    one_hour = analyze_multi_timeframe_order_blocks(data["one_hour"]["candles"])
    fifteen_minute = data["fifteen_minute"]
    four_bull = four_hour.get("bullish")
    one_bull = one_hour.get("bullish")
    four_valid = isinstance(four_bull, dict) and four_bull.get("status") == "valid_bullish_order_block"
    one_valid = isinstance(one_bull, dict) and one_bull.get("status") == "valid_bullish_order_block"
    confluence = False
    overlap = None
    confluence_status = "missing_valid_bullish_order_block"
    if four_valid and one_valid:
        overlap_low = max(float(four_bull["zone_low"]), float(one_bull["zone_low"]))
        overlap_high = min(float(four_bull["zone_high"]), float(one_bull["zone_high"]))
        gap = max(0.0, overlap_low - overlap_high)
        allowance = 0.5 * float(four_hour["atr14"])
        confluence = overlap_low <= overlap_high or gap <= allowance
        confluence_status = "4h_1h_bullish_OB_confluence" if confluence else "4h_1h_OB_zones_not_aligned"
        overlap = {
            "zone_low": round(overlap_low, 4),
            "zone_high": round(overlap_high, 4),
            "zones_overlap": overlap_low <= overlap_high,
            "gap": round(gap, 4),
            "maximum_allowed_gap": round(allowance, 4),
        }
    entry = None
    if confluence:
        entry = analyze_15m_order_block_entry(
            fifteen_minute["candles"], one_bull["zone_low"], one_bull["zone_high"]
        )
    return {
        "status": "entry_ready" if entry and entry.get("signal_ready") else "waiting_for_15m_or_OB_confluence",
        "symbol": data["symbol"],
        "name": data["name"],
        "timeframes": ["4h", "1h", "15m"],
        "source": data["source"],
        "sessions_loaded": data["sessions_loaded"],
        "candles": {
            "4h": data["four_hour"]["candles_count"],
            "1h": data["one_hour"]["candles_count"],
            "15m": data["fifteen_minute"]["candles_count"],
        },
        "order_blocks": {
            "4h": four_hour,
            "1h": one_hour,
            "bearish_blocks_are_resistance_context": True,
        },
        "confluence": {"status": confluence_status, "aligned": confluence, "details": overlap},
        "entry_confirmation_15m": entry,
        "entry_ready": bool(entry and entry.get("signal_ready")),
        "signals_created": 0,
        "trading_enabled": False,
        "note": "Research-only diagnostic. No signal is sent and no order is placed. The 4h candle is anchored 09:00-13:00 Tehran time; only actual TSETMC trades are used.",
    }


async def _run_short_term_entry_job(job_id: str, symbol: str, intraday_sessions: int) -> None:
    short_term_jobs[job_id]["status"] = "running"
    try:
        result = await asyncio.to_thread(
            _compute_short_term_entry_check, symbol, intraday_sessions
        )
        short_term_jobs[job_id].update(status="completed", result=result)
    except TsetmcError as exc:
        short_term_jobs[job_id].update(
            status="failed", error=str(exc), error_type="TsetmcError"
        )
    except Exception as exc:
        logger.exception("Unexpected short-term diagnostic failure for %s", symbol)
        short_term_jobs[job_id].update(
            status="failed",
            error="Unexpected internal error while building short-term diagnostic",
            error_type=type(exc).__name__,
        )


@app.get("/short-term-entry-check")
async def short_term_entry_check(symbol: str, intraday_sessions: int = 20) -> dict:
    """Queue a read-only diagnostic and return immediately to avoid proxy timeouts."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 10 <= intraday_sessions <= 20:
        raise HTTPException(status_code=400, detail="intraday_sessions must be between 10 and 20")

    for existing_id, job in short_term_jobs.items():
        if (
            job.get("symbol") == symbol
            and job.get("intraday_sessions") == intraday_sessions
            and job.get("status") in ("queued", "running")
        ):
            return {
                "status": job["status"],
                "job_id": existing_id,
                "status_url": f"/short-term-entry-check/jobs/{existing_id}",
                "poll_after_seconds": 3,
                "note": "An identical diagnostic is already in progress; reuse this job instead of starting another.",
            }

    # Keep only a small number of completed job summaries in process memory.
    while len(short_term_jobs) >= 5:
        removable_id = next(
            (
                key for key, value in short_term_jobs.items()
                if value.get("status") in ("completed", "failed")
            ),
            None,
        )
        if removable_id is None:
            raise HTTPException(status_code=429, detail="A short-term diagnostic is already running")
        del short_term_jobs[removable_id]

    job_id = uuid.uuid4().hex[:12]
    short_term_jobs[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "symbol": symbol,
        "intraday_sessions": intraday_sessions,
    }
    task = asyncio.create_task(_run_short_term_entry_job(job_id, symbol, intraday_sessions))
    short_term_job_tasks[job_id] = task
    task.add_done_callback(lambda completed, key=job_id: short_term_job_tasks.pop(key, None))
    return {
        "status": "queued",
        "job_id": job_id,
        "status_url": f"/short-term-entry-check/jobs/{job_id}",
        "poll_after_seconds": 3,
        "signals_created": 0,
        "trading_enabled": False,
        "note": "The read-only TSETMC diagnostic is running in the background. Open status_url to retrieve the result.",
    }


@app.get("/short-term-entry-check/jobs/{job_id}")
def short_term_entry_job_status(job_id: str) -> dict:
    """Return the state or completed result of a queued short-term diagnostic."""
    job = short_term_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Diagnostic job was not found; it may have expired after a restart.")
    return job

@app.get("/short-term-score-check")
def short_term_score_check(symbol: str, intraday_sessions: int = 20) -> dict:
    """Read-only 100-point short-term score from real 4h/1h/15m TSETMC data."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 10 <= intraday_sessions <= 20:
        raise HTTPException(status_code=400, detail="intraday_sessions must be between 10 and 20")
    try:
        data = TsetmcProvider().get_short_term_timeframes(symbol, intraday_sessions)
        four_hour = analyze_multi_timeframe_order_blocks(data["four_hour"]["candles"])
        one_hour = analyze_multi_timeframe_order_blocks(data["one_hour"]["candles"])
        four_bull = four_hour.get("bullish")
        one_bull = one_hour.get("bullish")
        entry = None
        if (
            isinstance(four_bull, dict) and four_bull.get("status") == "valid_bullish_order_block"
            and isinstance(one_bull, dict) and one_bull.get("status") == "valid_bullish_order_block"
        ):
            entry = analyze_15m_order_block_entry(
                data["fifteen_minute"]["candles"], one_bull["zone_low"], one_bull["zone_high"]
            )
        score = score_short_term_setup(four_hour, one_hour, entry)
        return {
            "symbol": data["symbol"],
            "name": data["name"],
            "horizon": "short_term",
            "timeframes": ["4h", "1h", "15m"],
            "source": data["source"],
            "sessions_loaded": data["sessions_loaded"],
            "candles": {
                "4h": data["four_hour"]["candles_count"],
                "1h": data["one_hour"]["candles_count"],
                "15m": data["fifteen_minute"]["candles_count"],
            },
            "four_hour_order_block": four_hour,
            "one_hour_order_block": one_hour,
            "entry_confirmation_15m": entry,
            **score,
            "signals_created": 0,
            "trading_enabled": False,
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if ("Invalid" in message or "sessions" in message or "Unsupported" in message) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc

@app.get("/long-term-entry-check")
def long_term_entry_check(symbol: str, intraday_sessions: int = 10) -> dict:
    """Read-only D1 breakout/retest plus real 15m entry confirmation."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 3 <= intraday_sessions <= 20:
        raise HTTPException(status_code=400, detail="intraday_sessions must be between 3 and 20")
    try:
        provider = TsetmcProvider()
        daily = provider.get_daily_candles(symbol=symbol, limit=260)
        daily_range = analyze_daily_range_breakout(daily["candles"], lookback=20)
        daily_technical = analyze_ohlcv(daily["candles"])
        daily_ob = daily_technical.get("order_block")
        if not daily_range.get("signal_ready"):
            return {
                "status": "waiting_for_D1_breakout_and_retest",
                "symbol": daily["symbol"],
                "name": daily["name"],
                "timeframe": "D1 + 15m",
                "daily_range": daily_range,
                "daily_order_block": daily_ob,
                "daily_ob_range_confluence": None,
                "entry_confirmation": None,
                "entry_ready": False,
                "signals_created": 0,
                "trading_enabled": False,
            }

        intraday = provider.get_intraday_history(
            symbol=symbol,
            sessions=intraday_sessions,
            interval_minutes=15,
        )
        entry = analyze_15m_retest_confirmation(
            intraday["candles"],
            daily_range["range_high"],
        )
        ob_aligned = False
        ob_alignment = "no_valid_bullish_D1_order_block"
        if isinstance(daily_ob, dict) and daily_ob.get("status") == "valid_bullish_order_block":
            try:
                zone_low = float(daily_ob["zone_low"])
                zone_high = float(daily_ob["zone_high"])
                ob_atr = float(daily_ob["atr14"])
                breakout_level = float(daily_range["range_high"])
                ob_aligned = (
                    zone_low - 0.5 * ob_atr
                    <= breakout_level
                    <= zone_high + 0.5 * ob_atr
                )
                ob_alignment = "aligned_with_D1_range_level" if ob_aligned else "valid_but_not_aligned_with_D1_range"
            except (KeyError, TypeError, ValueError, OverflowError):
                ob_alignment = "D1_order_block_data_incomplete"
        return {
            "status": "entry_ready" if entry.get("signal_ready") else "waiting_for_15m_confirmation",
            "symbol": daily["symbol"],
            "name": daily["name"],
            "timeframe": "D1 + 15m",
            "daily_range": daily_range,
            "daily_order_block": daily_ob,
            "daily_ob_range_confluence": {
                "status": ob_alignment,
                "aligned": ob_aligned,
                "note": "Order-block alignment is contextual confirmation, not a mandatory filter.",
            },
            "intraday_source": intraday["source"],
            "intraday_sessions_loaded": intraday["sessions_loaded"],
            "intraday_candles_count": intraday["candles_count"],
            "entry_confirmation": entry,
            "entry_ready": bool(entry.get("signal_ready")),
            "signals_created": 0,
            "trading_enabled": False,
            "note": "Entry readiness is a research confirmation only. No Telegram trade signal or order is created by this diagnostic endpoint.",
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if (
            "Invalid" in message or "limit" in message or "sessions" in message
            or "Unsupported" in message
        ) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/stock-score-check")
def stock_score_check(symbol: str, horizon: str = "long_term", flow_sessions: int = 20) -> dict:
    """Read-only complete 100-point score for long-term stocks using real TSETMC data."""
    if horizon not in ("short_term", "long_term"):
        raise HTTPException(status_code=400, detail="horizon must be short_term or long_term")
    if horizon == "short_term":
        raise HTTPException(
            status_code=503,
            detail="Validated multi-session 15-minute OHLCV and matching intraday investor-flow data are not available yet.",
        )
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 5 <= flow_sessions <= 100:
        raise HTTPException(status_code=400, detail="flow_sessions must be between 5 and 100")
    try:
        provider = TsetmcProvider()
        daily = provider.get_daily_candles(symbol=symbol, limit=520)
        weekly = build_weekly_candles(daily["candles"])
        technical = analyze_ohlcv(weekly)
        daily_range = analyze_daily_range_breakout(daily["candles"], lookback=20)
        flow_data = None
        flow = None
        if daily_range.get("score") is None or technical.get("status") != "partial_technical_analysis":
            combined = {
                "status": "insufficient_data",
                "final_score": None,
                "maximum_available_points": 100,
                "ranking_enabled": False,
                "reason": "validated D1 range analysis is unavailable",
            }
        else:
            technical["components"]["breakout_pullback"] = daily_range["score"]
            technical["technical_points"] = sum(
                value for value in technical["components"].values() if value is not None
            )
            technical["technical_percent"] = round(
                technical["technical_points"] / technical["technical_max_points"] * 100, 1
            )
            flow_data = provider.get_client_type_history_for_symbol(symbol, flow_sessions)
            flow_rows = [
                {"date": item["date"], "individual": item["individual"]}
                for item in flow_data["history"]
            ]
            flow = analyze_investor_flow(flow_rows)
            combined = combine_partial_scores(technical, flow)
        return {
            "symbol": daily["symbol"],
            "name": daily["name"],
            "horizon": horizon,
            "timeframe": "weekly",
            "technical_source": "TSETMC daily OHLCV aggregated to weekly",
            "flow_source": flow_data["source"] if flow_data else None,
            "weekly_candles_count": len(weekly),
            "flow_sessions_count": flow_data["sessions_count"] if flow_data else 0,
            "technical": technical,
            "daily_range": daily_range,
            "investor_flow": flow,
            **combined,
            "signals_created": 0,
            "trading_enabled": False,
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if ("Invalid" in message or "limit" in message) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/flow-check")
def flow_check(symbol: str, date: str) -> dict:
    """Read-only daily حقیقی/حقوقی flow and average-trader-strength diagnostic."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    try:
        result = TsetmcProvider().get_client_type(symbol=symbol, date_yyyymmdd=date)
        individual = result["individual"]
        buy_count = individual["buy_count"]
        sell_count = individual["sell_count"]
        buy_average = (
            individual["buy_value_rial"] / buy_count if buy_count > 0 else None
        )
        sell_average = (
            individual["sell_value_rial"] / sell_count if sell_count > 0 else None
        )
        strength_ratio = (
            buy_average / sell_average
            if buy_average is not None and sell_average not in (None, 0)
            else None
        )
        net_flow_rial = (
            individual["buy_value_rial"] - individual["sell_value_rial"]
        )
        return {
            **result,
            "individual": {
                **individual,
                "average_buy_value_per_buyer_rial": buy_average,
                "average_sell_value_per_seller_rial": sell_average,
                "buyer_to_seller_average_value_ratio": strength_ratio,
                "net_money_flow_rial": net_flow_rial,
                "net_money_flow_toman": net_flow_rial / 10,
            },
            "signals_created": 0,
            "trading_enabled": False,
            "note": (
                "Daily حقیقی/حقوقی totals only. This is not intraday order flow; "
                "a missing ratio means the required buyer/seller count or value was zero."
            ),
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if (
            "Invalid" in message or "Date must" in message
        ) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/flow-history-check")
def flow_history_check(symbol: str, limit: int = 20) -> dict:
    """Read-only multi-session حقیقی/حقوقی flow analysis; no trade signal."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    try:
        data = TsetmcProvider().get_client_type_history_for_symbol(symbol, limit)
        analysis_rows = [
            {"date": item["date"], "individual": item["individual"]}
            for item in data["history"]
        ]
        analysis = analyze_investor_flow(analysis_rows)
        return {
            "symbol": data["symbol"],
            "name": data["name"],
            "source": data["source"],
            "history_sessions": data["sessions_count"],
            **analysis,
            "signals_created": 0,
            "trading_enabled": False,
        }
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if ("Invalid" in message or "limit" in message) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/intraday-check")
def intraday_check(
    symbol: str,
    date: str,
    interval_minutes: int = 15,
) -> dict:
    """Read-only diagnostic: build intraday candles from TSETMC individual trades."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    try:
        return TsetmcProvider().get_intraday_candles(
            symbol=symbol,
            date_yyyymmdd=date,
            interval_minutes=interval_minutes,
        )
    except TsetmcError as exc:
        message = str(exc)
        status_code = 400 if (
            "Invalid" in message or "Date must" in message or "Unsupported" in message
        ) else 502
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/status")
def status() -> dict:
    return {
        "environment": settings.app_env,
        "live_data_enabled": settings.live_data_enabled,
        "tsetmc_enabled": settings.tsetmc_enabled,
        "telegram_enabled": settings.telegram_enabled,
        "scan_interval_minutes": settings.scan_interval_minutes,
        "news_interval_minutes": settings.news_interval_minutes,
        "official_news_feeds": {
            "codal_configured": bool(settings.codal_rss_url),
            "supervisor_configured": bool(settings.supervisor_rss_url),
            "media_feeds_configured": sum(
                1 for item in str(settings.media_rss_urls or "").split(";") if "=" in item
            ),
            "polling_enabled": bool(
                settings.codal_rss_url or settings.supervisor_rss_url or settings.media_rss_urls
            ),
        },
        "fundamentals": {
            "codal_lookup": "manual_read_only_diagnostic",
            "automated_fundamental_ranking": False,
            "score_requires_verified_period_unit_and_complete_statement": True,
        },
        "trading_enabled": False,
        "scanner": run_scan(),
    }


@app.post("/selection-cycle/start")
def selection_cycle_start(limit: int = 50, batch_size: int = 1) -> dict:
    """Create a persistent scan cycle from the current TSETMC liquidity prefilter."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 1 <= limit <= 50:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 50")
    if not 1 <= batch_size <= 5:
        raise HTTPException(status_code=400, detail="batch_size must be between 1 and 5")
    try:
        symbols = TsetmcProvider().get_symbols()
        pool = build_liquidity_candidate_pool(symbols, limit=limit)
        result = start_selection_cycle(pool["candidates"], batch_size=batch_size)
        return {
            **result,
            "source": "TSETMC market watch",
            "liquidity_prefilter_count": pool["candidate_count"],
            "signals_created": 0,
            "trading_enabled": False,
            "note": "This starts a queue only. Run the process endpoint to analyze up to two symbols per request; no trades or Telegram signals are created.",
        }
    except TsetmcError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/selection-cycle/process")
def selection_cycle_process(batch_size: int = 1) -> dict:
    """Process one small batch of real TSETMC data; default is one symbol."""
    if not settings.tsetmc_enabled:
        raise HTTPException(status_code=503, detail="TSETMC provider is disabled")
    if not 1 <= batch_size <= 2:
        raise HTTPException(status_code=400, detail="batch_size must be between 1 and 2")
    try:
        return process_selection_batch(batch_size=batch_size)
    except (TsetmcError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/selection-cycle/status")
def selection_cycle_status() -> dict:
    """Read-only persistent queue progress and validated per-horizon results."""
    return get_selection_cycle()


@app.get("/selection-cycle/rankings")
def selection_cycle_rankings(limit: int = 50) -> dict:
    """Rank only complete horizon scores under one shared unique-symbol cap."""
    if not 1 <= limit <= 50:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 50")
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
                "classification": score.get("classification"),
                "components": score.get("components"),
                "source": score.get("source"),
                "entry_ready": score.get("entry_ready"),
            })
    ranked = rank_by_horizon(candidates, limit=limit)
    return {
        **ranked,
        "cycle_status": state.get("status"),
        "generation": state.get("generation"),
        "processed_candidates": state.get("completed_candidates", 0),
        "failed_candidates": state.get("failed_candidates", 0),
        "signals_created": 0,
        "trading_enabled": False,
        "note": "Only validated complete scores are ranked. The shared 50-symbol cap applies across both horizons; this is research ranking, not a buy order.",
    }

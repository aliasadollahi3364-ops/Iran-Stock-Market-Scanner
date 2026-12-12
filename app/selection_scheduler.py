"""Clock-aligned, bounded scheduler for read-only TSETMC stock selection."""
from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.providers.tsetmc import TsetmcError, TsetmcProvider
from app.selection import build_liquidity_candidate_pool
from app.selection_queue import get_selection_cycle, start_selection_cycle
from app.selection_worker import process_selection_batch

TEHRAN = ZoneInfo("Asia/Tehran")
logger = logging.getLogger(__name__)
_tick_lock = threading.Lock()


def is_tsetmc_trading_session(now: datetime | None = None) -> bool:
    """TSE session approximation: Saturday–Thursday, 09:00–12:30 Tehran."""
    current = now or datetime.now(TEHRAN)
    if current.tzinfo is None:
        current = current.replace(tzinfo=TEHRAN)
    else:
        current = current.astimezone(TEHRAN)
    if current.weekday() == 4:  # Friday
        return False
    minute_of_day = current.hour * 60 + current.minute
    return 9 * 60 <= minute_of_day <= 12 * 60 + 30


def seconds_until_next_quarter(now: datetime | None = None) -> float:
    current = now or datetime.now(TEHRAN)
    if current.tzinfo is None:
        current = current.replace(tzinfo=TEHRAN)
    else:
        current = current.astimezone(TEHRAN)
    minute = (current.minute // 15 + 1) * 15
    boundary = current.replace(second=0, microsecond=0)
    if minute >= 60:
        boundary = boundary.replace(minute=0) + timedelta(hours=1)
    else:
        boundary = boundary.replace(minute=minute)
    return max(1.0, (boundary - current).total_seconds())


def run_selection_tick() -> dict[str, Any]:
    """Start or advance one persistent cycle by at most one symbol."""
    settings = get_settings()
    if not settings.tsetmc_enabled:
        return {"status": "disabled", "reason": "TSETMC_ENABLED is false"}
    if not settings.live_data_enabled:
        return {"status": "disabled", "reason": "LIVE_DATA_ENABLED is false"}
    if not is_tsetmc_trading_session():
        return {"status": "outside_trading_session", "processed": 0}
    if not _tick_lock.acquire(blocking=False):
        return {"status": "already_running", "processed": 0}
    try:
        state = get_selection_cycle()
        if state.get("status") not in ("queued", "running"):
            provider = TsetmcProvider()
            symbols = provider.get_symbols()
            pool = build_liquidity_candidate_pool(symbols, limit=50)
            started = start_selection_cycle(pool["candidates"], batch_size=1)
            if started.get("total_candidates", 0) == 0:
                return {
                    "status": "no_candidates",
                    "generation": started.get("generation"),
                    "processed": 0,
                }
        result = process_selection_batch(batch_size=1)
        return {
            **result,
            "scheduler": "automatic_15m",
            "signals_created": 0,
            "trading_enabled": False,
        }
    except TsetmcError as exc:
        logger.warning("TSETMC selection tick failed: %s", exc)
        return {"status": "provider_error", "error": str(exc)[:500], "processed": 0}
    finally:
        _tick_lock.release()


async def selection_scheduler_loop() -> None:
    """Run after each 15-minute boundary; no overlapping work within this process."""
    last_boundary: tuple[int, int, int, int, int] | None = None
    while True:
        now = datetime.now(TEHRAN)
        boundary_key = (now.year, now.month, now.day, now.hour, now.minute // 15)
        if (
            now.minute % 15 == 0
            and now.second < 10
            and boundary_key != last_boundary
        ):
            last_boundary = boundary_key
            try:
                result = await asyncio.to_thread(run_selection_tick)
                logger.info("Automatic stock selection tick: %s", result)
            except Exception:
                logger.exception("Unexpected automatic stock selection error")
        await asyncio.sleep(min(5.0, seconds_until_next_quarter(now)))

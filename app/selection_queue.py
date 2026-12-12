"""Persistent, bounded queue for staged stock-selection scans.

This queue stores only scanner work state. It never touches demo-account,
positions, transactions, user watchlists, or trading settings.
"""
from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any

from app.config import get_settings

MAX_CANDIDATES = 50
MAX_BATCH_SIZE = 5


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    path = Path(db_path or get_settings().database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_selection_queue(db_path: str | None = None) -> None:
    """Create queue-only tables without modifying any existing application data."""
    with _connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS selection_scan_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                generation INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'idle',
                total_candidates INTEGER NOT NULL DEFAULT 0,
                completed_candidates INTEGER NOT NULL DEFAULT 0,
                failed_candidates INTEGER NOT NULL DEFAULT 0,
                batch_size INTEGER NOT NULL DEFAULT 2,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO selection_scan_state (id) VALUES (1)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS selection_scan_candidates (
                generation INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                ins_code TEXT NOT NULL,
                traded_value_rial REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                result_json TEXT,
                error TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (generation, symbol)
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_selection_queue_pending
            ON selection_scan_candidates(generation, status, traded_value_rial DESC)
            """
        )


def start_selection_cycle(
    candidates: list[dict[str, Any]],
    batch_size: int = 2,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Start a new cycle from validated liquidity candidates (max 50 unique stocks)."""
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError("batch_size must be between 1 and 5")

    unique: dict[str, dict[str, Any]] = {}
    for row in candidates if isinstance(candidates, list) else []:
        if not isinstance(row, dict) or row.get("instrument_type") != "common_stock":
            continue
        symbol = str(row.get("symbol") or "").strip()
        ins_code = str(row.get("ins_code") or "").strip()
        try:
            traded_value = float(row.get("traded_value_rial"))
        except (TypeError, ValueError, OverflowError):
            continue
        if (
            not symbol or len(symbol) > 32 or not ins_code.isdecimal()
            or not math.isfinite(traded_value) or traded_value <= 0
        ):
            continue
        item = {
            "symbol": symbol,
            "name": str(row.get("name") or symbol),
            "ins_code": ins_code,
            "traded_value_rial": traded_value,
        }
        old = unique.get(symbol)
        if old is None or traded_value > old["traded_value_rial"]:
            unique[symbol] = item

    ordered = sorted(
        unique.values(),
        key=lambda item: (-item["traded_value_rial"], item["symbol"]),
    )[:MAX_CANDIDATES]

    with _connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        state = connection.execute(
            "SELECT generation FROM selection_scan_state WHERE id=1"
        ).fetchone()
        if state is None:
            raise RuntimeError("Selection queue is not initialized")
        generation = int(state["generation"]) + 1
        connection.execute(
            "DELETE FROM selection_scan_candidates WHERE generation < ?",
            (generation,),
        )
        connection.executemany(
            """
            INSERT INTO selection_scan_candidates
                (generation, symbol, name, ins_code, traded_value_rial, status)
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            [
                (
                    generation, item["symbol"], item["name"],
                    item["ins_code"], item["traded_value_rial"],
                )
                for item in ordered
            ],
        )
        connection.execute(
            """
            UPDATE selection_scan_state
            SET generation=?, status=?, total_candidates=?, completed_candidates=0,
                failed_candidates=0, batch_size=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=1
            """,
            (
                generation,
                "queued" if ordered else "no_candidates",
                len(ordered),
                batch_size,
            ),
        )
    return {
        "status": "queued" if ordered else "no_candidates",
        "generation": generation,
        "total_candidates": len(ordered),
        "batch_size": batch_size,
        "maximum_unique_symbols": MAX_CANDIDATES,
        "note": "Only common stocks with valid instrument codes and positive market value are queued; no scores or signals are fabricated.",
    }


def claim_selection_batch(
    generation: int | None = None,
    batch_size: int | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Atomically claim a small batch; concurrent workers cannot claim the same rows."""
    with _connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        state = connection.execute(
            "SELECT * FROM selection_scan_state WHERE id=1"
        ).fetchone()
        if state is None:
            raise RuntimeError("Selection queue is not initialized")
        active_generation = int(state["generation"])
        if generation is not None and generation != active_generation:
            return {"status": "stale_generation", "generation": active_generation, "items": []}
        size = batch_size if batch_size is not None else int(state["batch_size"])
        if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_BATCH_SIZE:
            raise ValueError("batch_size must be between 1 and 5")
        rows = connection.execute(
            """
            SELECT symbol, name, ins_code, traded_value_rial
            FROM selection_scan_candidates
            WHERE generation=? AND status='pending'
            ORDER BY traded_value_rial DESC, symbol
            LIMIT ?
            """,
            (active_generation, size),
        ).fetchall()
        for row in rows:
            connection.execute(
                """
                UPDATE selection_scan_candidates
                SET status='processing', updated_at=CURRENT_TIMESTAMP
                WHERE generation=? AND symbol=? AND status='pending'
                """,
                (active_generation, row["symbol"]),
            )
        if not rows:
            pending = connection.execute(
                """
                SELECT COUNT(*) FROM selection_scan_candidates
                WHERE generation=? AND status IN ('pending','processing')
                """,
                (active_generation,),
            ).fetchone()[0]
            if pending == 0 and state["status"] not in ("complete", "no_candidates"):
                connection.execute(
                    "UPDATE selection_scan_state SET status='complete', updated_at=CURRENT_TIMESTAMP WHERE id=1"
                )
        elif state["status"] in ("queued", "running"):
            connection.execute(
                "UPDATE selection_scan_state SET status='running', updated_at=CURRENT_TIMESTAMP WHERE id=1"
            )
    return {
        "status": "claimed" if rows else "empty",
        "generation": active_generation,
        "items": [dict(row) for row in rows],
    }


def finish_selection_candidate(
    generation: int,
    symbol: str,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Persist one real analysis result or a failure; incomplete data stays unranked."""
    symbol = str(symbol or "").strip()
    if not symbol:
        raise ValueError("symbol is required")
    if result is not None and not isinstance(result, dict):
        raise ValueError("result must be a dictionary")
    success = (
        isinstance(result, dict)
        and result.get("data_validated") is True
        and result.get("instrument_type") == "common_stock"
        and result.get("status") == "complete"
    )
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False) if success else None
    status = "complete" if success else "failed"
    error_text = None if success else str(error or (result or {}).get("reason") or "incomplete_or_invalid_data")[:500]

    with _connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute(
            """
            SELECT status FROM selection_scan_candidates
            WHERE generation=? AND symbol=?
            """,
            (generation, symbol),
        ).fetchone()
        if current is None:
            return {"status": "not_found", "generation": generation, "symbol": symbol}
        if current["status"] in ("complete", "failed"):
            return {"status": "already_finished", "generation": generation, "symbol": symbol}
        connection.execute(
            """
            UPDATE selection_scan_candidates
            SET status=?, result_json=?, error=?, updated_at=CURRENT_TIMESTAMP
            WHERE generation=? AND symbol=?
            """,
            (status, payload, error_text, generation, symbol),
        )
        connection.execute(
            """
            UPDATE selection_scan_state
            SET completed_candidates=completed_candidates+1,
                failed_candidates=failed_candidates+?,
                updated_at=CURRENT_TIMESTAMP
            WHERE id=1 AND generation=?
            """,
            (0 if success else 1, generation),
        )
        remaining = connection.execute(
            """
            SELECT COUNT(*) FROM selection_scan_candidates
            WHERE generation=? AND status IN ('pending','processing')
            """,
            (generation,),
        ).fetchone()[0]
        if remaining == 0:
            connection.execute(
                "UPDATE selection_scan_state SET status='complete', updated_at=CURRENT_TIMESTAMP WHERE id=1 AND generation=?",
                (generation,),
            )
    return {"status": status, "generation": generation, "symbol": symbol}


def get_selection_cycle(db_path: str | None = None) -> dict[str, Any]:
    """Return queue progress and only fully validated candidate results."""
    with _connect(db_path) as connection:
        state = connection.execute(
            "SELECT * FROM selection_scan_state WHERE id=1"
        ).fetchone()
        if state is None:
            return {"status": "not_initialized"}
        generation = int(state["generation"])
        rows = connection.execute(
            """
            SELECT symbol, name, status, result_json, error, updated_at
            FROM selection_scan_candidates
            WHERE generation=?
            ORDER BY traded_value_rial DESC, symbol
            """,
            (generation,),
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        if item.get("result_json"):
            try:
                item["result"] = json.loads(item.pop("result_json"))
            except json.JSONDecodeError:
                item["result"] = None
                item["status"] = "failed"
                item["error"] = "stored_result_json_invalid"
        else:
            item.pop("result_json", None)
        results.append(item)
    return {
        "status": state["status"],
        "generation": generation,
        "total_candidates": state["total_candidates"],
        "completed_candidates": state["completed_candidates"],
        "failed_candidates": state["failed_candidates"],
        "batch_size": state["batch_size"],
        "remaining_candidates": max(
            0, state["total_candidates"] - state["completed_candidates"]
        ),
        "items": results,
        "signals_created": 0,
        "trading_enabled": False,
    }

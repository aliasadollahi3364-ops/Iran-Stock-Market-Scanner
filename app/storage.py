import json
import sqlite3
from pathlib import Path
from app.config import get_settings

DEMO_INITIAL_BALANCE_TOMAN = 20_000_000
MAX_POSITION_COST_TOMAN = DEMO_INITIAL_BALANCE_TOMAN // 5


class PaperTradeError(ValueError):
    pass


def connect() -> sqlite3.Connection:
    db_path = Path(get_settings().database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=15)
    connection.row_factory = sqlite3.Row
    return connection


def initialize() -> None:
    with connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
                symbol TEXT PRIMARY KEY,
                name TEXT,
                score INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'monitor',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS scan_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                source_status TEXT NOT NULL,
                symbols_scanned INTEGER NOT NULL DEFAULT 0,
                notes TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS official_news (
                item_id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                link TEXT NOT NULL DEFAULT '',
                published_at TEXT NOT NULL DEFAULT '',
                classification TEXT NOT NULL,
                fetched_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS paper_accounts (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                currency TEXT NOT NULL DEFAULT 'IRR',
                initial_balance_toman INTEGER NOT NULL,
                cash_balance_toman INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO paper_accounts
                (id, currency, initial_balance_toman, cash_balance_toman)
            VALUES (1, 'IRR', ?, ?)
            """,
            (DEMO_INITIAL_BALANCE_TOMAN, DEMO_INITIAL_BALANCE_TOMAN),
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS paper_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT,
                side TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                price_rial REAL NOT NULL DEFAULT 0,
                amount_toman INTEGER NOT NULL DEFAULT 0,
                note TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS paper_positions (
                symbol TEXT PRIMARY KEY,
                name TEXT,
                quantity INTEGER NOT NULL DEFAULT 0,
                average_price_rial REAL NOT NULL DEFAULT 0,
                horizon TEXT NOT NULL DEFAULT 'long_term',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                side TEXT NOT NULL DEFAULT 'buy',
                entry_price_rial REAL NOT NULL,
                stop_loss_rial REAL NOT NULL,
                target1_rial REAL NOT NULL,
                target2_rial REAL NOT NULL,
                target3_rial REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                target1_hit INTEGER NOT NULL DEFAULT 0,
                target2_hit INTEGER NOT NULL DEFAULT 0,
                target3_hit INTEGER NOT NULL DEFAULT 0,
                stop_hit INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS paper_position_tranches (
                symbol TEXT NOT NULL,
                tranche INTEGER NOT NULL CHECK (tranche IN (1, 2)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (symbol, tranche)
            )
            """
        )


        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS diagnostic_jobs (
                job_id TEXT PRIMARY KEY,
                job_type TEXT NOT NULL,
                symbol TEXT NOT NULL,
                intraday_sessions INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                result_json TEXT,
                error TEXT,
                error_type TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_diagnostic_jobs_queue
            ON diagnostic_jobs(job_type, status, created_at)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS intraday_session_candles (
                ins_code TEXT NOT NULL,
                session_date TEXT NOT NULL,
                candles_15m_json TEXT NOT NULL,
                candles_1h_json TEXT NOT NULL,
                candles_4h_json TEXT NOT NULL,
                trades_received INTEGER NOT NULL DEFAULT 0,
                saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (ins_code, session_date)
            )
            """
        )


def execute_paper_trade(
    symbol: str,
    name: str,
    side: str,
    quantity: int,
    price_rial: float,
    horizon: str,
    tranche: int | None = None,
) -> dict:
    symbol = symbol.strip().upper()
    name = name.strip() or symbol
    side = side.lower()
    if not symbol or len(symbol) > 32:
        raise PaperTradeError("نماد نامعتبر است.")
    if side not in ("buy", "sell"):
        raise PaperTradeError("نوع معامله باید buy یا sell باشد.")
    if quantity <= 0 or quantity > 10_000_000:
        raise PaperTradeError("تعداد سهم باید عددی مثبت و معتبر باشد.")
    if price_rial <= 0:
        raise PaperTradeError("قیمت ریالی باید بزرگ‌تر از صفر باشد.")
    if horizon not in ("short_term", "long_term"):
        raise PaperTradeError("افق معامله باید short_term یا long_term باشد.")
    if tranche not in (None, 1, 2):
        raise PaperTradeError("شماره پله باید ۱ یا ۲ باشد.")
    if side == "buy" and horizon == "long_term" and tranche is None:
        raise PaperTradeError("برای خرید بلندمدت شماره پله ۱ یا ۲ را مشخص کنید.")
    amount_toman = int(round(quantity * price_rial / 10))
    if amount_toman <= 0:
        raise PaperTradeError("ارزش معامله پس از تبدیل ریال به تومان معتبر نیست.")

    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        account = connection.execute(
            "SELECT cash_balance_toman FROM paper_accounts WHERE id = 1"
        ).fetchone()
        if account is None:
            raise PaperTradeError("حساب دمو هنوز ایجاد نشده است.")

        position = connection.execute(
            "SELECT quantity, average_price_rial, horizon FROM paper_positions WHERE symbol = ?",
            (symbol,),
        ).fetchone()

        if side == "buy":
            if horizon == "long_term":
                if tranche == 1:
                    if position is not None:
                        raise PaperTradeError("پله اول فقط برای شروع موقعیت جدید مجاز است؛ موقعیت فعلی هنوز باز است.")
                    connection.execute(
                        "DELETE FROM paper_position_tranches WHERE symbol = ?", (symbol,)
                    )
                elif tranche == 2:
                    if position is None or position["horizon"] != "long_term":
                        raise PaperTradeError("برای ثبت پله دوم، ابتدا باید پله اول خرید بلندمدت باز باشد.")
                    first = connection.execute(
                        "SELECT 1 FROM paper_position_tranches WHERE symbol = ? AND tranche = 1",
                        (symbol,),
                    ).fetchone()
                    second = connection.execute(
                        "SELECT 1 FROM paper_position_tranches WHERE symbol = ? AND tranche = 2",
                        (symbol,),
                    ).fetchone()
                    if first is None:
                        raise PaperTradeError("ثبت پله دوم بدون ثبت پله اول مجاز نیست.")
                    if second is not None:
                        raise PaperTradeError("پله دوم این موقعیت قبلاً ثبت شده است.")
            if amount_toman > account["cash_balance_toman"]:
                raise PaperTradeError("موجودی نقد حساب دمو کافی نیست.")
            old_qty = position["quantity"] if position else 0
            old_avg = position["average_price_rial"] if position else 0.0
            old_cost_toman = int(round(old_qty * old_avg / 10))
            new_cost_toman = old_cost_toman + amount_toman
            if new_cost_toman > MAX_POSITION_COST_TOMAN:
                raise PaperTradeError("سقف مجاز هر نماد در حساب دمو ۴ میلیون تومان است.")
            if position and position["horizon"] != horizon:
                raise PaperTradeError("برای یک نماد، افق کوتاه‌مدت و بلندمدت را در یک موقعیت مخلوط نکنید.")
            new_qty = old_qty + quantity
            new_avg = ((old_qty * old_avg) + (quantity * price_rial)) / new_qty
            connection.execute(
                """
                INSERT INTO paper_positions (symbol, name, quantity, average_price_rial, horizon, updated_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(symbol) DO UPDATE SET
                    name=excluded.name, quantity=excluded.quantity,
                    average_price_rial=excluded.average_price_rial,
                    horizon=excluded.horizon, updated_at=CURRENT_TIMESTAMP
                """,
                (symbol, name, new_qty, new_avg, horizon),
            )
            if horizon == "long_term":
                connection.execute(
                    "INSERT INTO paper_position_tranches (symbol, tranche) VALUES (?, ?)",
                    (symbol, tranche),
                )
            connection.execute(
                "UPDATE paper_accounts SET cash_balance_toman = cash_balance_toman - ? WHERE id = 1",
                (amount_toman,),
            )
        else:
            if position is None or position["quantity"] < quantity:
                raise PaperTradeError("تعداد سهم کافی برای فروش مجازی وجود ندارد.")
            remaining = position["quantity"] - quantity
            if remaining == 0:
                connection.execute("DELETE FROM paper_positions WHERE symbol = ?", (symbol,))
                connection.execute("DELETE FROM paper_position_tranches WHERE symbol = ?", (symbol,))
            else:
                connection.execute(
                    "UPDATE paper_positions SET quantity = ?, updated_at=CURRENT_TIMESTAMP WHERE symbol = ?",
                    (remaining, symbol),
                )
            connection.execute(
                "UPDATE paper_accounts SET cash_balance_toman = cash_balance_toman + ? WHERE id = 1",
                (amount_toman,),
            )

        note = f"horizon={horizon}; tranche={tranche or 'n/a'}; price unit=IRR"
        connection.execute(
            """
            INSERT INTO paper_transactions (symbol, side, quantity, price_rial, amount_toman, note)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (symbol, side, quantity, price_rial, amount_toman, note),
        )
        connection.commit()

    return {
        "status": "recorded",
        "account_type": "paper_demo",
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "price_rial": price_rial,
        "amount_toman": amount_toman,
        "horizon": horizon,
        "tranche": tranche,
        "real_orders_enabled": False,
    }


def get_demo_account() -> dict:
    with connect() as connection:
        account = connection.execute(
            """
            SELECT initial_balance_toman, cash_balance_toman, created_at
            FROM paper_accounts WHERE id = 1
            """
        ).fetchone()
        positions = connection.execute(
            """
            SELECT symbol, name, quantity, average_price_rial, horizon
            FROM paper_positions ORDER BY symbol
            """
        ).fetchall()
        transactions = connection.execute(
            """
            SELECT id, symbol, side, quantity, price_rial, amount_toman, note, created_at
            FROM paper_transactions ORDER BY id DESC LIMIT 20
            """
        ).fetchall()

    if account is None:
        raise RuntimeError("Demo account has not been initialized")

    return {
        "account_type": "paper_demo",
        "currency": "IRR",
        "initial_balance_toman": account["initial_balance_toman"],
        "cash_balance_toman": account["cash_balance_toman"],
        "created_at": account["created_at"],
        "positions": [dict(row) for row in positions],
        "recent_transactions": [dict(row) for row in transactions],
        "real_orders_enabled": False,
    }



def get_watchlist() -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT symbol, name, score, status, updated_at FROM watchlist ORDER BY score DESC, symbol"
        ).fetchall()
    return [dict(row) for row in rows]


def get_open_signals() -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT id, symbol, name, side, entry_price_rial, stop_loss_rial,
                   target1_rial, target2_rial, target3_rial,
                   target1_hit, target2_hit, target3_hit, created_at
            FROM signals WHERE status = 'open' ORDER BY created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def add_watchlist_symbol(symbol: str, name: str = "", score: int = 0) -> dict:
    symbol = symbol.strip().upper()
    name = name.strip() or symbol
    if not symbol or len(symbol) > 32 or not 0 <= score <= 100:
        raise ValueError("نماد یا امتیاز واچ‌لیست نامعتبر است.")
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO watchlist (symbol, name, score, status, updated_at)
            VALUES (?, ?, ?, 'monitor', CURRENT_TIMESTAMP)
            ON CONFLICT(symbol) DO UPDATE SET
                name=excluded.name, score=excluded.score, updated_at=CURRENT_TIMESTAMP
            """,
            (symbol, name, score),
        )
    return {"status": "saved", "symbol": symbol, "name": name, "score": score}


def evaluate_open_signals(symbol: str, price_rial: float) -> list[dict]:
    """Update target/stop milestones from a validated live price; caller sends alerts."""
    if price_rial <= 0:
        return []
    events: list[dict] = []
    symbol = symbol.strip().upper()
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT * FROM signals WHERE symbol = ? AND status = 'open'",
            (symbol,),
        ).fetchall()
        for row in rows:
            event = {"signal_id": row["id"], "symbol": symbol, "price_rial": price_rial}
            changed = False
            if row["side"] == "buy":
                if not row["stop_hit"] and price_rial <= row["stop_loss_rial"]:
                    connection.execute(
                        "UPDATE signals SET stop_hit=1, status='stopped', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (row["id"],),
                    )
                    event["event"] = "stop_loss"
                    events.append(event)
                    continue
                for n in (1, 2, 3):
                    key = f"target{n}_hit"
                    target = row[f"target{n}_rial"]
                    if not row[key] and price_rial >= target:
                        connection.execute(
                            f"UPDATE signals SET {key}=1, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                            (row["id"],),
                        )
                        event["event"] = f"target{n}"
                        event["target_rial"] = target
                        events.append(event.copy())
                        changed = True
                if row["target3_hit"] or (changed and price_rial >= row["target3_rial"]):
                    connection.execute(
                        "UPDATE signals SET status='target3_reached', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (row["id"],),
                    )
            else:
                if not row["stop_hit"] and price_rial >= row["stop_loss_rial"]:
                    connection.execute(
                        "UPDATE signals SET stop_hit=1, status='stopped', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (row["id"],),
                    )
                    event["event"] = "stop_loss"
                    events.append(event)
                    continue
                for n in (1, 2, 3):
                    key = f"target{n}_hit"
                    target = row[f"target{n}_rial"]
                    if not row[key] and price_rial <= target:
                        connection.execute(
                            f"UPDATE signals SET {key}=1, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                            (row["id"],),
                        )
                        event["event"] = f"target{n}"
                        event["target_rial"] = target
                        events.append(event.copy())
                        changed = True
                if row["target3_hit"] or (changed and price_rial <= row["target3_rial"]):
                    connection.execute(
                        "UPDATE signals SET status='target3_reached', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (row["id"],),
                    )
    return events


def create_diagnostic_job(job_id: str, symbol: str, sessions: int) -> dict:
    """Persist a read-only diagnostic request without touching demo trading data."""
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        active = connection.execute(
            """
            SELECT job_id, status FROM diagnostic_jobs
            WHERE job_type='short_term_entry' AND symbol=? AND intraday_sessions=?
              AND status IN ('queued','running')
            ORDER BY created_at LIMIT 1
            """,
            (symbol, sessions),
        ).fetchone()
        if active is not None:
            return {"created": False, "job_id": active["job_id"], "status": active["status"]}
        connection.execute(
            """
            INSERT INTO diagnostic_jobs
                (job_id, job_type, symbol, intraday_sessions, status)
            VALUES (?, 'short_term_entry', ?, ?, 'queued')
            """,
            (job_id, symbol, sessions),
        )
    return {"created": True, "job_id": job_id, "status": "queued"}


def recover_diagnostic_jobs() -> int:
    """Requeue jobs interrupted by a process restart; completed history is preserved."""
    with connect() as connection:
        cursor = connection.execute(
            """
            UPDATE diagnostic_jobs
            SET status='queued', updated_at=CURRENT_TIMESTAMP
            WHERE job_type='short_term_entry' AND status='running'
            """
        )
        return cursor.rowcount


def claim_next_diagnostic_job() -> dict | None:
    """Atomically claim one job; the single app worker keeps TSETMC load bounded."""
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """
            SELECT job_id, symbol, intraday_sessions
            FROM diagnostic_jobs
            WHERE job_type='short_term_entry' AND status='queued'
            ORDER BY created_at, rowid LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None
        connection.execute(
            """
            UPDATE diagnostic_jobs
            SET status='running', updated_at=CURRENT_TIMESTAMP
            WHERE job_id=? AND status='queued'
            """,
            (row["job_id"],),
        )
        return dict(row)


def finish_diagnostic_job(
    job_id: str,
    *,
    status: str,
    result: dict | None = None,
    error: str | None = None,
    error_type: str | None = None,
) -> None:
    if status not in ("completed", "failed"):
        raise ValueError("Diagnostic job terminal status must be completed or failed")
    result_json = json.dumps(result, ensure_ascii=False, allow_nan=False) if result is not None else None
    with connect() as connection:
        connection.execute(
            """
            UPDATE diagnostic_jobs
            SET status=?, result_json=?, error=?, error_type=?, updated_at=CURRENT_TIMESTAMP
            WHERE job_id=?
            """,
            (status, result_json, error, error_type, job_id),
        )


def get_diagnostic_job(job_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            """
            SELECT job_id, status, symbol, intraday_sessions, result_json,
                   error, error_type, created_at, updated_at
            FROM diagnostic_jobs WHERE job_id=?
            """,
            (job_id,),
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    result_json = item.pop("result_json")
    item["result"] = json.loads(result_json) if result_json else None
    return item


def get_active_diagnostic_job(symbol: str, sessions: int) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            """
            SELECT job_id, status FROM diagnostic_jobs
            WHERE job_type='short_term_entry' AND symbol=? AND intraday_sessions=?
              AND status IN ('queued','running')
            ORDER BY created_at LIMIT 1
            """,
            (symbol, sessions),
        ).fetchone()
    return dict(row) if row is not None else None


def get_intraday_session_cache(ins_code: str, session_date: str) -> dict | None:
    """Load completed real-trade OHLCV bars for one instrument session."""
    with connect() as connection:
        row = connection.execute(
            """
            SELECT candles_15m_json, candles_1h_json, candles_4h_json, trades_received
            FROM intraday_session_candles WHERE ins_code=? AND session_date=?
            """,
            (ins_code, session_date),
        ).fetchone()
    if row is None:
        return None
    return {
        "candles_15m": json.loads(row["candles_15m_json"]),
        "candles_1h": json.loads(row["candles_1h_json"]),
        "candles_4h": json.loads(row["candles_4h_json"]),
        "trades_received": int(row["trades_received"]),
    }


def save_intraday_session_cache(
    ins_code: str,
    session_date: str,
    candles_15m: list[dict],
    candles_1h: list[dict],
    candles_4h: list[dict],
    trades_received: int,
) -> None:
    """Persist only completed OHLCV bars derived from actual TSETMC trades."""
    payloads = (
        json.dumps(candles_15m, ensure_ascii=False, allow_nan=False),
        json.dumps(candles_1h, ensure_ascii=False, allow_nan=False),
        json.dumps(candles_4h, ensure_ascii=False, allow_nan=False),
    )
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO intraday_session_candles
                (ins_code, session_date, candles_15m_json, candles_1h_json,
                 candles_4h_json, trades_received, saved_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(ins_code, session_date) DO UPDATE SET
                candles_15m_json=excluded.candles_15m_json,
                candles_1h_json=excluded.candles_1h_json,
                candles_4h_json=excluded.candles_4h_json,
                trades_received=excluded.trades_received,
                saved_at=CURRENT_TIMESTAMP
            """,
            (ins_code, session_date, *payloads, max(0, int(trades_received))),
        )
        # Bound local disk growth while retaining enough sessions for repeated scans.
        connection.execute(
            """
            DELETE FROM intraday_session_candles
            WHERE ins_code=? AND session_date NOT IN (
                SELECT session_date FROM intraday_session_candles
                WHERE ins_code=? ORDER BY session_date DESC LIMIT 60
            )
            """,
            (ins_code, ins_code),
        )

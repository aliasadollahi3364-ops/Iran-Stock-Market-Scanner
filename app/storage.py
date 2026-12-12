import sqlite3
from pathlib import Path
from app.config import get_settings

DEMO_INITIAL_BALANCE_TOMAN = 20_000_000


def connect() -> sqlite3.Connection:
    db_path = Path(get_settings().database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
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
        # Additive, idempotent paper-account setup. Existing watchlists and
        # scan history are left untouched; the opening deposit is never repeated.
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

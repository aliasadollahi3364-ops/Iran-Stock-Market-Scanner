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
            CREATE TABLE IF NOT EXISTS paper_position_tranches (
                symbol TEXT NOT NULL,
                tranche INTEGER NOT NULL CHECK (tranche IN (1, 2)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (symbol, tranche)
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

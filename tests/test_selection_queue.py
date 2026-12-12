from app.selection_queue import (
    claim_selection_batch,
    finish_selection_candidate,
    get_selection_cycle,
    initialize_selection_queue,
    start_selection_cycle,
)


def _candidate(symbol, value, instrument_type="common_stock", ins_code=None):
    return {
        "symbol": symbol,
        "name": f"name-{symbol}",
        "instrument_type": instrument_type,
        "ins_code": ins_code or str(1000 + len(symbol)),
        "traded_value_rial": value,
    }


def test_queue_is_bounded_deduplicated_and_persistent(tmp_path):
    db = str(tmp_path / "queue.db")
    initialize_selection_queue(db)
    rows = [
        _candidate("AAA", 100),
        _candidate("BBB", 300),
        _candidate("AAA", 200),
        _candidate("FUND", 999, "fund_unit"),
        _candidate("BAD", 500, ins_code="not-numeric"),
    ]
    started = start_selection_cycle(rows, batch_size=2, db_path=db)
    assert started["total_candidates"] == 2
    assert started["batch_size"] == 2

    batch = claim_selection_batch(db_path=db)
    assert [item["symbol"] for item in batch["items"]] == ["BBB", "AAA"]
    assert get_selection_cycle(db)["status"] == "running"


def test_claims_are_limited_and_generation_guarded(tmp_path):
    db = str(tmp_path / "queue.db")
    initialize_selection_queue(db)
    candidates = [_candidate(f"S{i}", 1000 - i) for i in range(8)]
    started = start_selection_cycle(candidates, batch_size=5, db_path=db)

    stale = claim_selection_batch(generation=started["generation"] - 1, db_path=db)
    assert stale["status"] == "stale_generation"
    batch = claim_selection_batch(db_path=db)
    assert len(batch["items"]) == 5
    assert len({item["symbol"] for item in batch["items"]}) == 5


def test_only_complete_validated_common_stock_result_is_persisted(tmp_path):
    db = str(tmp_path / "queue.db")
    initialize_selection_queue(db)
    started = start_selection_cycle([_candidate("AAA", 100)], db_path=db)
    claim_selection_batch(db_path=db)

    result = {
        "status": "complete",
        "instrument_type": "common_stock",
        "data_validated": True,
        "score": 82.5,
        "reasons": ["داده معتبر"],
    }
    saved = finish_selection_candidate(
        started["generation"], "AAA", result=result, db_path=db
    )
    assert saved["status"] == "complete"

    state = get_selection_cycle(db)
    assert state["status"] == "complete"
    assert state["completed_candidates"] == 1
    assert state["items"][0]["result"]["score"] == 82.5


def test_incomplete_result_is_failed_not_rankable(tmp_path):
    db = str(tmp_path / "queue.db")
    initialize_selection_queue(db)
    started = start_selection_cycle([_candidate("AAA", 100)], db_path=db)
    claim_selection_batch(db_path=db)

    saved = finish_selection_candidate(
        started["generation"],
        "AAA",
        result={"status": "partial", "score": 0},
        db_path=db,
    )
    assert saved["status"] == "failed"
    state = get_selection_cycle(db)
    assert state["failed_candidates"] == 1
    assert state["items"][0]["result"] if "result" in state["items"][0] else None is None
    assert state["items"][0]["error"] == "incomplete_or_invalid_data"


def test_queue_does_not_modify_demo_account_or_user_watchlist(tmp_path):
    db = str(tmp_path / "queue.db")
    import sqlite3

    with sqlite3.connect(db) as connection:
        connection.execute(
            "CREATE TABLE paper_accounts (id INTEGER PRIMARY KEY, cash_balance_toman INTEGER)"
        )
        connection.execute("INSERT INTO paper_accounts VALUES (1, 1234567)")
        connection.execute("CREATE TABLE watchlist (symbol TEXT PRIMARY KEY, score INTEGER)")
        connection.execute("INSERT INTO watchlist VALUES ('USER', 77)")

    initialize_selection_queue(db)
    start_selection_cycle([_candidate("AAA", 100)], db_path=db)

    with sqlite3.connect(db) as connection:
        assert connection.execute(
            "SELECT cash_balance_toman FROM paper_accounts WHERE id=1"
        ).fetchone()[0] == 1234567
        assert connection.execute(
            "SELECT score FROM watchlist WHERE symbol='USER'"
        ).fetchone()[0] == 77

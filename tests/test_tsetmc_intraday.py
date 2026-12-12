from app.providers.tsetmc import TsetmcError, TsetmcProvider


def test_build_15m_candles_from_real_trade_rows():
    trades = [
        {"minutes_since_midnight": 9 * 60, "price_rial": 100, "volume": 10},
        {"minutes_since_midnight": 9 * 60 + 7, "price_rial": 110, "volume": 20},
        {"minutes_since_midnight": 9 * 60 + 14, "price_rial": 105, "volume": 5},
        {"minutes_since_midnight": 9 * 60 + 15, "price_rial": 120, "volume": 7},
    ]
    candles = TsetmcProvider.build_ohlcv(trades, 15)
    assert len(candles) == 2
    assert candles[0] == {
        "time": "09:00",
        "open": 100.0,
        "high": 110.0,
        "low": 100.0,
        "close": 105.0,
        "volume": 35,
        "trade_count": 3,
        "source": "TSETMC individual trades",
    }
    assert candles[1]["time"] == "09:15"
    assert candles[1]["open"] == candles[1]["close"] == 120.0


def test_build_ohlcv_rejects_unsupported_interval():
    try:
        TsetmcProvider.build_ohlcv([], 7)
    except TsetmcError as exc:
        assert "Unsupported" in str(exc)
    else:
        raise AssertionError("unsupported interval should fail")


def test_build_ohlcv_omits_empty_intervals():
    trades = [
        {"minutes_since_midnight": 540, "price_rial": 100, "volume": 1},
        {"minutes_since_midnight": 570, "price_rial": 105, "volume": 2},
    ]
    candles = TsetmcProvider.build_ohlcv(trades, 15)
    assert [item["time"] for item in candles] == ["09:00", "09:30"]

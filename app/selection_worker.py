"""Bounded real-data worker for the persistent stock-selection queue.

Each claimed symbol is analyzed independently for both horizons. A horizon is
rankable only when every required real-data input validates successfully.
"""
from __future__ import annotations

from typing import Any

from app.flow_analysis import analyze_investor_flow
from app.order_blocks import analyze_multi_timeframe_order_blocks, analyze_15m_order_block_entry
from app.providers.tsetmc import TsetmcError, TsetmcProvider
from app.scoring import combine_partial_scores
from app.selection import score_short_term_setup
from app.selection_queue import (
    claim_selection_batch,
    finish_selection_candidate,
    initialize_selection_queue,
)
from app.technical_analysis import analyze_ohlcv, analyze_daily_range_breakout
from app.timeframes import build_weekly_candles


def _short_term_score(provider: TsetmcProvider, symbol: str) -> dict[str, Any]:
    data = provider.get_short_term_timeframes(symbol, sessions=10)
    four_hour = analyze_multi_timeframe_order_blocks(data["four_hour"]["candles"])
    one_hour = analyze_multi_timeframe_order_blocks(data["one_hour"]["candles"])
    four_bull = four_hour.get("bullish")
    one_bull = one_hour.get("bullish")
    entry = None
    if (
        isinstance(four_bull, dict)
        and four_bull.get("status") == "valid_bullish_order_block"
        and isinstance(one_bull, dict)
        and one_bull.get("status") == "valid_bullish_order_block"
    ):
        entry = analyze_15m_order_block_entry(
            data["fifteen_minute"]["candles"],
            one_bull["zone_low"],
            one_bull["zone_high"],
        )
    score = score_short_term_setup(four_hour, one_hour, entry)
    if score.get("status") != "complete_score" or score.get("final_score") is None:
        return {
            "status": "insufficient_data",
            "reason": score.get("reason", "valid 4h and 1h bullish OBs were not both found"),
            "source": data["source"],
        }
    return {
        "status": "complete_score",
        "horizon": "short_term",
        "score": score["final_score"],
        "classification": score["classification"],
        "reasons": score["reasons"],
        "components": score["components"],
        "entry_ready": score["entry_ready"],
        "timeframes": ["4h", "1h", "15m"],
        "source": data["source"],
        "sessions_loaded": data["sessions_loaded"],
        "candles": {
            "4h": data["four_hour"]["candles_count"],
            "1h": data["one_hour"]["candles_count"],
            "15m": data["fifteen_minute"]["candles_count"],
        },
        "data_validated": True,
    }


def _long_term_score(provider: TsetmcProvider, symbol: str) -> dict[str, Any]:
    daily = provider.get_daily_candles(symbol=symbol, limit=520)
    weekly = build_weekly_candles(daily["candles"])
    technical = analyze_ohlcv(weekly)
    daily_range = analyze_daily_range_breakout(daily["candles"], lookback=20)
    if (
        technical.get("status") != "partial_technical_analysis"
        or daily_range.get("score") is None
    ):
        return {
            "status": "insufficient_data",
            "reason": "validated weekly technical analysis and D1 range score are required",
        }
    technical["components"]["breakout_pullback"] = daily_range["score"]
    technical["technical_points"] = sum(
        value for value in technical["components"].values() if value is not None
    )
    technical["technical_percent"] = round(
        technical["technical_points"] / technical["technical_max_points"] * 100, 1
    )
    flow_data = provider.get_client_type_history_for_symbol(symbol, limit=20)
    flow_rows = [
        {"date": item["date"], "individual": item["individual"]}
        for item in flow_data["history"]
    ]
    flow = analyze_investor_flow(flow_rows)
    combined = combine_partial_scores(technical, flow)
    if combined.get("status") != "complete_score" or combined.get("final_score") is None:
        return {
            "status": "insufficient_data",
            "reason": combined.get("reason", "validated multi-session investor flow is unavailable"),
            "weekly_candles_count": len(weekly),
            "flow_sessions_count": flow_data.get("sessions_count", 0),
        }
    return {
        "status": "complete_score",
        "horizon": "long_term",
        "score": combined["final_score"],
        "classification": combined["classification"],
        "reasons": [
            f"امتیاز فنی هفتگی: {technical['technical_points']} از {technical['technical_max_points']}",
            f"امتیاز جریان پول حقیقی: {flow['real_money_flow_score']} از ۱۵",
            f"قدرت خریدار حقیقی: {flow['buyer_strength_score']} از ۱۰",
            f"وضعیت شکست و بازآزمایی D1: {daily_range.get('status', 'نامشخص')}",
        ],
        "components": combined["components"],
        "weekly_candles_count": len(weekly),
        "flow_sessions_count": flow_data["sessions_count"],
        "daily_range": daily_range,
        "flow": flow,
        "timeframes": ["D1", "weekly"],
        "source": "TSETMC daily history and client-type history",
        "data_validated": True,
    }


def process_selection_batch(
    batch_size: int = 1,
    provider: TsetmcProvider | None = None,
) -> dict[str, Any]:
    """Claim and process at most two symbols; persist only complete horizon scores."""
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 2:
        raise ValueError("batch_size must be between 1 and 2")
    initialize_selection_queue()
    market = provider or TsetmcProvider()
    batch = claim_selection_batch(batch_size=batch_size)
    processed: list[dict[str, Any]] = []
    for candidate in batch["items"]:
        symbol = candidate["symbol"]
        horizon_results: list[dict[str, Any]] = []
        errors: dict[str, str] = {}
        for horizon, analyzer in (
            ("short_term", _short_term_score),
            ("long_term", _long_term_score),
        ):
            try:
                result = analyzer(market, symbol)
                if result.get("status") == "complete_score" and result.get("data_validated") is True:
                    horizon_results.append(result)
                else:
                    errors[horizon] = str(result.get("reason") or "incomplete_real_data")
            except TsetmcError as exc:
                errors[horizon] = str(exc)[:500]

        complete = bool(horizon_results)
        stored = {
            "status": "complete" if complete else "insufficient_data",
            "instrument_type": "common_stock",
            "data_validated": complete,
            "symbol": symbol,
            "name": candidate["name"],
            "horizon_scores": horizon_results,
            "horizon_errors": errors,
            "source": "TSETMC",
        }
        saved = finish_selection_candidate(
            batch["generation"],
            symbol,
            result=stored if complete else None,
            error="; ".join(f"{key}: {value}" for key, value in errors.items()),
        )
        processed.append({
            "symbol": symbol,
            "queue_status": saved["status"],
            "completed_horizons": [item["horizon"] for item in horizon_results],
            "errors": errors,
        })
    return {
        "status": "processed" if processed else batch["status"],
        "generation": batch["generation"],
        "claimed": len(batch["items"]),
        "processed": processed,
        "signals_created": 0,
        "trading_enabled": False,
        "note": "At most two symbols are processed per request. Only fully validated horizon scores are stored for ranking; missing data is never replaced with synthetic values.",
    }

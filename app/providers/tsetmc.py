import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any
from app.instruments import classify_asset_type

logger = logging.getLogger(__name__)

MARKET_WATCH_URL = (
    "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"
    "?market=0&industrialGroup="
    "&paperTypes[0]=1&paperTypes[1]=2&paperTypes[2]=3"
    "&paperTypes[3]=4&paperTypes[4]=5&paperTypes[5]=6"
    "&paperTypes[6]=7&paperTypes[7]=8&paperTypes[8]=9"
    "&showTraded=false&withBestLimits=false&hEven=0&RefID=0"
)

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    "Origin": "https://www.tsetmc.com",
    "Referer": "https://www.tsetmc.com/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    ),
}


class TsetmcError(RuntimeError):
    pass


def _flatten(row: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, dict):
            result.update(value)
        else:
            result[key] = value
    return result


def _first(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return value
    return None


class TsetmcProvider:
    """Read-only TSETMC market-watch adapter. It never places orders."""

    def _get_json(
        self, url: str, *, timeout: int = 20, attempts: int = 3
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(attempts):
            request = urllib.request.Request(url, headers=HEADERS, method="GET")
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    raw = response.read().decode("utf-8", errors="replace")
                break
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in (500, 502, 503, 504) or attempt == attempts - 1:
                    raise TsetmcError(f"TSETMC HTTP status {exc.code}") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt == attempts - 1:
                    raise TsetmcError(
                        f"TSETMC connection failed: {type(exc).__name__}"
                    ) from exc
            except Exception as exc:
                raise TsetmcError(
                    f"TSETMC connection failed: {type(exc).__name__}"
                ) from exc
            if attempt < attempts - 1:
                time.sleep(2 * (attempt + 1))
        else:
            raise TsetmcError(
                f"TSETMC connection failed: {type(last_error).__name__ if last_error else 'unknown'}"
            )

        if any(marker in raw for marker in ("مسدود", "دسترسی شما", "General Error Detected")):
            raise TsetmcError("TSETMC access appears blocked from this server")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise TsetmcError("TSETMC returned a non-JSON response") from exc
        if not isinstance(data, dict):
            raise TsetmcError("TSETMC response has an unexpected format")
        return data

    def get_symbols(self) -> list[dict[str, Any]]:
        data = self._get_json(MARKET_WATCH_URL)
        rows = data.get("marketwatch")
        if isinstance(rows, dict):
            rows = rows.get("marketwatch") or rows.get("data")
        if not isinstance(rows, list):
            raise TsetmcError("TSETMC marketwatch list is missing")

        symbols: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            row = _flatten(raw)
            code = str(_first(row, "insCode", "instrumentCode") or "").strip()
            symbol = str(_first(row, "lva", "lVal18AFC", "symbol") or "").strip()
            name = str(_first(row, "lvc", "lVal30", "name") or symbol).strip()
            if not code.isdecimal() or not symbol or code in seen:
                continue

            # TSETMC market-watch compact fields:
            # pdv=last price, pcl=closing price, qtj=traded volume,
            # ztt=trade count, qtc=traded value.
            last = _first(row, "pdv", "pDrCotVal", "pl")
            close = _first(row, "pcl", "pClosing", "pc")
            volume = _first(row, "qtj", "qTotTran5J", "tvol")
            trade_count = _first(row, "ztt", "zTotTran")
            traded_value = _first(row, "qtc", "qTotCap")

            try:
                last_value = float(last)
                close_value = float(close)
                volume_value = int(float(volume or 0))
                trade_count_value = int(float(trade_count or 0))
                traded_value_value = float(traded_value or 0)
            except (TypeError, ValueError):
                continue
            if last_value <= 0 or close_value <= 0 or volume_value < 0:
                continue

            asset_type_code = _first(row, "yVal", "yval")
            seen.add(code)
            symbols.append({
                "ins_code": code,
                "symbol": symbol,
                "name": name,
                "asset_type_code": asset_type_code,
                "instrument_type": classify_asset_type(asset_type_code),
                "last_price_rial": last_value,
                "close_price_rial": close_value,
                "volume": volume_value,
                "trade_count": trade_count_value,
                "traded_value_rial": traded_value_value,
                "flow": row.get("flow"),
                "source": "TSETMC",
            })

        if not symbols:
            raise TsetmcError(
                "TSETMC returned no rows passing strict symbol/price validation"
            )
        return symbols

    def get_ohlcv(self, symbol: str, interval: str) -> list[dict[str, Any]]:
        # Market-watch snapshots are not historical 15-minute candles.
        # Do not fabricate OHLCV or convert daily data into intraday candles.
        return []

    def get_daily_history(self, ins_code: str, limit: int = 260) -> list[dict[str, Any]]:
        """Fetch real daily OHLCV history from TSETMC closing-price records."""
        if not str(ins_code).isdecimal():
            raise TsetmcError("Invalid TSETMC instrument code")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 1000:
            raise TsetmcError("Daily history limit must be between 1 and 1000")

        url = (
            "https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/"
            f"{ins_code}/{limit}"
        )
        data = self._get_json(url)
        rows = data.get("closingPriceDaily")
        if not isinstance(rows, list):
            raise TsetmcError("TSETMC daily closing-price list is missing")

        by_date: dict[str, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                raw_date = str(int(row["dEven"]))
                from datetime import datetime
                date_value = datetime.strptime(raw_date, "%Y%m%d").date()
                open_price = float(row["priceFirst"])
                high_price = float(row["priceMax"])
                low_price = float(row["priceMin"])
                close_price = float(row["pClosing"])
                volume = int(float(row["qTotTran5J"]))
                trade_count = int(float(row.get("zTotTran") or 0))
                if min(open_price, high_price, low_price, close_price) <= 0:
                    continue
                if low_price > min(open_price, close_price) or high_price < max(open_price, close_price):
                    continue
                if low_price > high_price or volume < 0 or trade_count < 0:
                    continue
                by_date[date_value.isoformat()] = {
                    "date": date_value.isoformat(),
                    "open": open_price,
                    "high": high_price,
                    "low": low_price,
                    "close": close_price,
                    "volume": volume,
                    "trade_count": trade_count,
                    "source": "TSETMC daily closing-price history",
                }
            except (KeyError, TypeError, ValueError, OverflowError):
                continue

        candles = [by_date[key] for key in sorted(by_date)]
        if not candles:
            raise TsetmcError("No valid daily OHLCV rows were returned for this instrument")
        return candles

    def get_daily_candles(self, symbol: str, limit: int = 260) -> dict[str, Any]:
        """Resolve a unique common stock and return its real daily history."""
        matches = [
            item for item in self.get_symbols()
            if item["symbol"] == symbol.strip()
            and item.get("instrument_type") == "common_stock"
        ]
        if len(matches) != 1:
            raise TsetmcError("Common-stock symbol was not found uniquely in TSETMC market watch")
        instrument = matches[0]
        candles = self.get_daily_history(instrument["ins_code"], limit)
        return {
            "status": "connected",
            "source": "TSETMC daily closing-price history",
            "symbol": instrument["symbol"],
            "name": instrument["name"],
            "ins_code": instrument["ins_code"],
            "candles_count": len(candles),
            "first_date": candles[0]["date"],
            "last_date": candles[-1]["date"],
            "candles": candles,
            "signals_created": 0,
            "trading_enabled": False,
        }

    def get_client_type_history(self, ins_code: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Fetch TSETMC individual/legal client buy/sell totals for one day."""
        from datetime import datetime

        if not str(ins_code).isdecimal():
            raise TsetmcError("Invalid TSETMC instrument code")
        try:
            datetime.strptime(date_yyyymmdd, "%Y%m%d")
        except (TypeError, ValueError) as exc:
            raise TsetmcError("Date must be Gregorian YYYYMMDD") from exc

        url = (
            "https://cdn.tsetmc.com/api/ClientType/GetClientTypeHistory/"
            f"{ins_code}/{date_yyyymmdd}"
        )
        data = self._get_json(url)
        row = data.get("clientType")
        if not isinstance(row, dict):
            raise TsetmcError("TSETMC client-type record is missing")

        def read_number(*keys: str) -> int:
            value = _first(row, *keys)
            try:
                number = int(float(value))
            except (TypeError, ValueError, OverflowError) as exc:
                raise TsetmcError(
                    f"TSETMC client-type field is missing or invalid: {keys[0]}"
                ) from exc
            if number < 0:
                raise TsetmcError("TSETMC client-type values cannot be negative")
            return number

        return {
            "date": date_yyyymmdd,
            "individual": {
                "buy_volume": read_number("buy_I_Volume"),
                "buy_value_rial": read_number("buy_I_Value"),
                "buy_count": read_number("buy_I_Count", "buy_CountI"),
                "sell_volume": read_number("sell_I_Volume"),
                "sell_value_rial": read_number("sell_I_Value"),
                "sell_count": read_number("sell_I_Count", "sell_CountI"),
            },
            "legal": {
                "buy_volume": read_number("buy_N_Volume"),
                "buy_value_rial": read_number("buy_N_Value"),
                "buy_count": read_number("buy_N_Count", "buy_CountN"),
                "sell_volume": read_number("sell_N_Volume"),
                "sell_value_rial": read_number("sell_N_Value"),
                "sell_count": read_number("sell_N_Count", "sell_CountN"),
            },
            "source": "TSETMC ClientType history",
        }

    def get_client_type_series(self, ins_code: str, limit: int = 20) -> list[dict[str, Any]]:
        """Fetch validated multi-session individual/legal flow history."""
        if not str(ins_code).isdecimal():
            raise TsetmcError("Invalid TSETMC instrument code")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 5 <= limit <= 100:
            raise TsetmcError("Client-type history limit must be between 5 and 100")

        data = self._get_json(
            f"https://cdn.tsetmc.com/api/ClientType/GetClientTypeHistory/{ins_code}"
        )
        rows = data.get("clientType")
        if not isinstance(rows, list):
            raise TsetmcError("TSETMC client-type history list is missing")

        result: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw_date = _first(row, "recDate", "dEven")
            try:
                date_value = str(int(raw_date))
                from datetime import datetime
                datetime.strptime(date_value, "%Y%m%d")
                item: dict[str, Any] = {"date": date_value}
                for group, suffix in (("individual", "I"), ("legal", "N")):
                    values: dict[str, int] = {}
                    for side in ("buy", "sell"):
                        for field, api_field in (
                            ("volume", f"{side}_{suffix}_Volume"),
                            ("value_rial", f"{side}_{suffix}_Value"),
                            ("count", f"{side}_{suffix}_Count"),
                        ):
                            value = int(float(row[api_field]))
                            if value < 0:
                                raise ValueError("negative client-type value")
                            values[f"{side}_{field}"] = value
                    item[group] = values
                result.append(item)
            except (KeyError, TypeError, ValueError, OverflowError):
                continue

        # Keep the last row per date, then return the most recent sessions.
        by_date = {item["date"]: item for item in result}
        ordered = [by_date[key] for key in sorted(by_date)]
        if len(ordered) < 5:
            raise TsetmcError("Fewer than five valid client-type sessions were returned")
        return ordered[-limit:]

    def get_client_type_history_for_symbol(self, symbol: str, limit: int = 20) -> dict[str, Any]:
        """Resolve one common stock and return its recent daily client-type series."""
        matches = [
            item for item in self.get_symbols()
            if item["symbol"] == symbol.strip()
            and item.get("instrument_type") == "common_stock"
        ]
        if len(matches) != 1:
            raise TsetmcError("Common-stock symbol was not found uniquely in TSETMC market watch")
        instrument = matches[0]
        history = self.get_client_type_series(instrument["ins_code"], limit)
        return {
            "symbol": instrument["symbol"],
            "name": instrument["name"],
            "ins_code": instrument["ins_code"],
            "sessions_count": len(history),
            "history": history,
            "source": "TSETMC ClientType history",
        }

    def get_client_type(self, symbol: str, date_yyyymmdd: str) -> dict[str, Any]:
        """Resolve one common stock and return its daily individual/legal flows."""
        matches = [
            item for item in self.get_symbols()
            if item["symbol"] == symbol.strip()
            and item.get("instrument_type") == "common_stock"
        ]
        if len(matches) != 1:
            raise TsetmcError("Common-stock symbol was not found uniquely in TSETMC market watch")
        instrument = matches[0]
        return {
            "symbol": instrument["symbol"],
            "name": instrument["name"],
            "ins_code": instrument["ins_code"],
            **self.get_client_type_history(instrument["ins_code"], date_yyyymmdd),
        }

    def get_intraday_trades(self, ins_code: str, date_yyyymmdd: str) -> list[dict[str, Any]]:
        """Fetch individual trades for one instrument and Gregorian date."""
        if not str(ins_code).isdecimal():
            raise TsetmcError("Invalid TSETMC instrument code")
        if (
            len(date_yyyymmdd) != 8
            or not date_yyyymmdd.isdecimal()
            or date_yyyymmdd[:4] < "2000"
        ):
            raise TsetmcError("Date must be Gregorian YYYYMMDD")
        url = (
            "https://cdn.tsetmc.com/api/Trade/GetTradeHistory/"
            f"{ins_code}/{date_yyyymmdd}/false"
        )
        # Intraday history is fetched in a bounded worker pool; keep each
        # request short and do not let one slow session consume a long retry window.
        data = self._get_json(url, timeout=10, attempts=1)
        rows = data.get("tradeHistory")
        if not isinstance(rows, list):
            raise TsetmcError("TSETMC trade history list is missing")

        trades: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                raw_time = int(row["hEven"])
                hour, remainder = divmod(raw_time, 10000)
                minute, second = divmod(remainder, 100)
                if hour > 23 or minute > 59 or second > 59:
                    continue
                price = float(row["pTran"])
                volume = int(float(row["qTitTran"]))
                if price <= 0 or volume <= 0:
                    continue
                trades.append({
                    "time": f"{hour:02d}:{minute:02d}:{second:02d}",
                    "minutes_since_midnight": hour * 60 + minute,
                    "price_rial": price,
                    "volume": volume,
                })
            except (KeyError, TypeError, ValueError):
                continue
        trades.sort(key=lambda item: item["minutes_since_midnight"])
        if not trades:
            raise TsetmcError(
                "No valid individual trades were returned for this instrument/date"
            )
        return trades

    @staticmethod
    def build_ohlcv(trades: list[dict[str, Any]], interval_minutes: int = 15) -> list[dict[str, Any]]:
        """Aggregate real timestamped trades into fixed intraday OHLCV candles."""
        if interval_minutes not in (5, 15, 30, 60, 240):
            raise TsetmcError("Unsupported candle interval")
        buckets: dict[int, list[dict[str, Any]]] = {}
        for trade in trades:
            minute = int(trade["minutes_since_midnight"])
            if interval_minutes == 240:
                # Anchor the four-hour chart bar to Tehran's 09:00 session open.
                if minute < 540 or minute >= 780:
                    continue
                bucket = 540
            else:
                bucket = (minute // interval_minutes) * interval_minutes
            buckets.setdefault(bucket, []).append(trade)

        candles: list[dict[str, Any]] = []
        for bucket in sorted(buckets):
            items = buckets[bucket]
            prices = [float(item["price_rial"]) for item in items]
            candles.append({
                "time": f"{bucket // 60:02d}:{bucket % 60:02d}",
                "open": prices[0],
                "high": max(prices),
                "low": min(prices),
                "close": prices[-1],
                "volume": sum(int(item["volume"]) for item in items),
                "trade_count": len(items),
                "source": "TSETMC individual trades",
            })
        return candles

    def get_intraday_history(
        self, symbol: str, sessions: int = 10, interval_minutes: int = 15
    ) -> dict[str, Any]:
        """Build multi-session intraday candles exclusively from actual TSETMC trades."""
        from datetime import datetime
        from zoneinfo import ZoneInfo

        if isinstance(sessions, bool) or not isinstance(sessions, int) or not 3 <= sessions <= 20:
            raise TsetmcError("Intraday sessions must be between 3 and 20")
        if interval_minutes not in (5, 15, 30, 60, 240):
            raise TsetmcError("Unsupported candle interval")

        matches = [
            item for item in self.get_symbols()
            if item["symbol"] == symbol.strip()
            and item.get("instrument_type") == "common_stock"
        ]
        if len(matches) != 1:
            raise TsetmcError("Common-stock symbol was not found uniquely in TSETMC market watch")
        instrument = matches[0]
        daily = self.get_daily_history(instrument["ins_code"], limit=260)
        dates = [item["date"].replace("-", "") for item in daily[-sessions:]]
        if len(dates) < 3:
            raise TsetmcError("Fewer than three daily sessions are available for intraday history")

        tehran_now = datetime.now(ZoneInfo("Asia/Tehran"))
        today = tehran_now.strftime("%Y%m%d")
        current_minute = tehran_now.hour * 60 + tehran_now.minute
        all_candles: list[dict[str, Any]] = []
        trades_total = 0
        sessions_loaded = 0

        for date_value in dates:
            try:
                trades = self.get_intraday_trades(instrument["ins_code"], date_value)
            except TsetmcError:
                # A missing trade-history day is not replaced with synthetic candles.
                continue
            trades_total += len(trades)
            candles = self.build_ohlcv(trades, interval_minutes)
            if date_value == today and current_minute < 12 * 60 + 30:
                candles = [
                    candle for candle in candles
                    if (
                        int(candle["time"][:2]) * 60
                        + int(candle["time"][3:])
                        + interval_minutes
                    ) <= current_minute
                ]
            for candle in candles:
                all_candles.append({**candle, "date": date_value})
            if candles:
                sessions_loaded += 1

        all_candles.sort(key=lambda item: (item["date"], item["time"]))
        minimum_candles = 20 if interval_minutes == 240 else 50
        if len(all_candles) < minimum_candles:
            raise TsetmcError(
                f"Only {len(all_candles)} completed real intraday candles were returned; at least {minimum_candles} are required"
            )
        return {
            "status": "connected",
            "source": "TSETMC individual trades aggregated by session",
            "symbol": instrument["symbol"],
            "name": instrument["name"],
            "ins_code": instrument["ins_code"],
            "interval_minutes": interval_minutes,
            "requested_sessions": sessions,
            "sessions_loaded": sessions_loaded,
            "trades_received": trades_total,
            "candles_count": len(all_candles),
            "first_date": all_candles[0]["date"],
            "last_date": all_candles[-1]["date"],
            "candles": all_candles,
            "note": "Only completed candles aggregated from actual trades are included; missing intervals and unavailable sessions are not fabricated.",
        }

    def get_short_term_timeframes(
        self, symbol: str, sessions: int = 20
    ) -> dict[str, Any]:
        """Fetch each real trade session once and build 1h and session-anchored 4h bars."""
        from datetime import datetime
        from zoneinfo import ZoneInfo

        if isinstance(sessions, bool) or not isinstance(sessions, int) or not 10 <= sessions <= 20:
            raise TsetmcError("Short-term history sessions must be between 10 and 20")
        matches = [
            item for item in self.get_symbols()
            if item["symbol"] == symbol.strip()
            and item.get("instrument_type") == "common_stock"
        ]
        if len(matches) != 1:
            raise TsetmcError("Common-stock symbol was not found uniquely in TSETMC market watch")
        instrument = matches[0]
        daily = self.get_daily_history(instrument["ins_code"], limit=260)
        dates = [item["date"].replace("-", "") for item in daily[-sessions:]]
        if len(dates) < 10:
            raise TsetmcError("Fewer than ten daily sessions are available for short-term history")
        tehran_now = datetime.now(ZoneInfo("Asia/Tehran"))
        today = tehran_now.strftime("%Y%m%d")
        current_minute = tehran_now.hour * 60 + tehran_now.minute
        fifteen_minute: list[dict[str, Any]] = []
        one_hour: list[dict[str, Any]] = []
        four_hour: list[dict[str, Any]] = []
        trades_total = 0
        sessions_loaded = 0
        # Keep at most two raw trade-history responses in memory. Process each
        # completed session immediately instead of retaining all 20 sessions.
        from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

        def append_session(date_value: str, trades: list[dict[str, Any]]) -> None:
            nonlocal trades_total, sessions_loaded
            trades_total += len(trades)
            bars_15m = self.build_ohlcv(trades, 15)
            bars_1h = [
                bar for bar in self.build_ohlcv(trades, 60)
                if int(bar["time"][:2]) * 60 + int(bar["time"][3:]) + 60 <= 12 * 60 + 30
            ]
            bars_4h = self.build_ohlcv(trades, 240)
            if date_value == today:
                bars_15m = [
                    bar for bar in bars_15m
                    if int(bar["time"][:2]) * 60 + int(bar["time"][3:]) + 15 <= current_minute
                ]
                bars_1h = [
                    bar for bar in bars_1h
                    if int(bar["time"][:2]) * 60 + int(bar["time"][3:]) + 60 <= current_minute
                ]
                bars_4h = [bar for bar in bars_4h if 780 <= current_minute]
            fifteen_minute.extend({**bar, "date": date_value} for bar in bars_15m)
            one_hour.extend({**bar, "date": date_value} for bar in bars_1h)
            four_hour.extend({**bar, "date": date_value} for bar in bars_4h)
            if bars_1h:
                sessions_loaded += 1

        date_iter = iter(dates)
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures: dict[Any, str] = {}

            def submit_next() -> bool:
                try:
                    date_value = next(date_iter)
                except StopIteration:
                    return False
                future = executor.submit(
                    self.get_intraday_trades, instrument["ins_code"], date_value
                )
                futures[future] = date_value
                return True

            submit_next()
            submit_next()
            while futures:
                completed, _ = wait(tuple(futures), return_when=FIRST_COMPLETED)
                for future in completed:
                    date_value = futures.pop(future)
                    try:
                        trades = future.result()
                    except TsetmcError as exc:
                        logger.warning(
                            "TSETMC intraday session unavailable for %s on %s: %s",
                            symbol, date_value, exc,
                        )
                    else:
                        append_session(date_value, trades)
                        del trades
                    submit_next()
        fifteen_minute.sort(key=lambda item: (item["date"], item["time"]))
        one_hour.sort(key=lambda item: (item["date"], item["time"]))
        four_hour.sort(key=lambda item: (item["date"], item["time"]))
        if len(fifteen_minute) < 50:
            raise TsetmcError(
                f"Only {len(fifteen_minute)} completed real 15m candles were returned; at least 50 are required"
            )
        if len(one_hour) < 50:
            raise TsetmcError(f"Only {len(one_hour)} completed real 1h candles were returned; at least 50 are required")
        if len(four_hour) < 20:
            raise TsetmcError(f"Only {len(four_hour)} completed real 4h session candles were returned; at least 20 are required")
        return {
            "status": "connected",
            "source": "TSETMC individual trades",
            "symbol": instrument["symbol"],
            "name": instrument["name"],
            "requested_sessions": sessions,
            "sessions_loaded": sessions_loaded,
            "trades_received": trades_total,
            "fifteen_minute": {
                "timeframe": "15m",
                "candles_count": len(fifteen_minute),
                "candles": fifteen_minute,
            },
            "one_hour": {"timeframe": "1h", "candles_count": len(one_hour), "candles": one_hour},
            "four_hour": {
                "timeframe": "4h",
                "candles_count": len(four_hour),
                "candles": four_hour,
                "bar_definition": "09:00-13:00 Tehran session-anchored four-hour bar",
            },
            "note": "Both timeframes use real individual trades; 4h session bars complete at 13:00 Tehran time.",
        }
    def get_intraday_candles(
        self, symbol: str, date_yyyymmdd: str, interval_minutes: int = 15
    ) -> dict[str, Any]:
        """Resolve a market-watch symbol and build candles from actual trades."""
        matches = [item for item in self.get_symbols() if item["symbol"] == symbol.strip()]
        if len(matches) != 1:
            raise TsetmcError("Symbol was not found uniquely in TSETMC market watch")
        instrument = matches[0]
        trades = self.get_intraday_trades(instrument["ins_code"], date_yyyymmdd)
        candles = self.build_ohlcv(trades, interval_minutes)
        return {
            "status": "connected",
            "source": "TSETMC individual trades",
            "symbol": instrument["symbol"],
            "name": instrument["name"],
            "ins_code": instrument["ins_code"],
            "date": date_yyyymmdd,
            "interval_minutes": interval_minutes,
            "trades_received": len(trades),
            "candles_count": len(candles),
            "candles": candles,
            "note": "Candles are aggregated from returned individual trades; empty intervals are omitted.",
        }

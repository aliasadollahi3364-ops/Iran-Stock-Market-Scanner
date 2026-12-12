import json
import logging
import urllib.error
import urllib.request
from typing import Any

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


class TsetmcProvider:
    """Read-only TSETMC market-watch adapter. It never places orders."""

    def _get_json(self, url: str) -> dict[str, Any]:
        request = urllib.request.Request(url, headers=HEADERS, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raise TsetmcError(f"TSETMC HTTP status {exc.code}") from exc
        except Exception as exc:
            raise TsetmcError(f"TSETMC connection failed: {type(exc).__name__}") from exc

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
            code = str(row.get("insCode") or row.get("instrumentCode") or "").strip()
            symbol = str(row.get("lVal18AFC") or row.get("symbol") or "").strip()
            name = str(row.get("lVal30") or row.get("name") or symbol).strip()
            if not code.isdecimal() or not symbol or code in seen:
                continue

            last = row.get("pDrCotVal", row.get("pl"))
            close = row.get("pClosing", row.get("pc"))
            volume = row.get("qTotTran5J", row.get("tvol"))
            try:
                last_value = float(last)
                close_value = float(close)
                volume_value = int(float(volume or 0))
            except (TypeError, ValueError):
                continue
            if last_value <= 0 or close_value <= 0 or volume_value < 0:
                continue

            seen.add(code)
            symbols.append({
                "ins_code": code,
                "symbol": symbol,
                "name": name,
                "last_price_rial": last_value,
                "close_price_rial": close_value,
                "volume": volume_value,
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

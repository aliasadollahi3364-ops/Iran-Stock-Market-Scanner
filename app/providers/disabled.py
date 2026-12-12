from app.providers.base import MarketDataProvider


class DisabledMarketDataProvider(MarketDataProvider):
    """Safe placeholder: never fabricates prices or market signals."""

    def get_symbols(self) -> list[dict]:
        return []

    def get_ohlcv(self, symbol: str, interval: str) -> list[dict]:
        return []

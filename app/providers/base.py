from abc import ABC, abstractmethod
from typing import Any


class MarketDataProvider(ABC):
    @abstractmethod
    def get_symbols(self) -> list[dict[str, Any]]:
        """Return validated tradable symbols."""

    @abstractmethod
    def get_ohlcv(self, symbol: str, interval: str) -> list[dict[str, Any]]:
        """Return validated OHLCV candles."""

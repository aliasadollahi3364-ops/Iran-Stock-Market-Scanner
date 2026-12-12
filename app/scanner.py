from app.config import get_settings
from app.providers.disabled import DisabledMarketDataProvider


def run_scan() -> dict:
    settings = get_settings()
    if not settings.live_data_enabled:
        return {
            "status": "disabled",
            "symbols_scanned": 0,
            "signals_created": 0,
            "message": "Live market data is disabled; no signals were generated.",
        }

    # Live mode intentionally remains unavailable until a provider has been
    # selected, validated, and implemented. Never emit synthetic signals.
    provider = DisabledMarketDataProvider()
    return {
        "status": "provider_unavailable",
        "symbols_scanned": len(provider.get_symbols()),
        "signals_created": 0,
        "message": "No validated live data provider is configured.",
    }

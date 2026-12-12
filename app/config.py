from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Iran Stock Market Scanner"
    app_env: str = "demo"
    database_path: str = "data/stock_hunter.db"
    live_data_enabled: bool = False
    tsetmc_enabled: bool = False
    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    scan_interval_minutes: int = 15
    news_interval_minutes: int = 5
    codal_rss_url: str = ""
    supervisor_rss_url: str = ""
    media_rss_urls: str = "irna=https://www.irna.ir/rss/tp/20;mehr=https://www.mehrnews.com/rss/tp/25"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()

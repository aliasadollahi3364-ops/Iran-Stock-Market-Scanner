"""Five-minute poller for configured official and media RSS/Atom sources."""
from __future__ import annotations

import asyncio
import logging

from app.config import get_settings
from app.official_news import poll_configured_official_feeds

logger = logging.getLogger(__name__)


async def official_news_scheduler_loop() -> None:
    while True:
        settings = get_settings()
        if settings.codal_rss_url or settings.supervisor_rss_url or settings.media_rss_urls:
            try:
                result = await asyncio.to_thread(poll_configured_official_feeds)
                logger.info("Official news poll: %s", result)
            except Exception:
                logger.exception("Unexpected official news polling error")
        await asyncio.sleep(max(1, settings.news_interval_minutes) * 60)

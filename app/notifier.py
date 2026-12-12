import logging
import urllib.parse
import urllib.request
from app.config import get_settings

logger = logging.getLogger(__name__)


def send_telegram(message: str) -> bool:
    settings = get_settings()
    if not settings.telegram_enabled:
        logger.info("Telegram notifications disabled.")
        return False
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.warning("Telegram enabled but credentials are missing.")
        return False

    url = (
        "https://api.telegram.org/bot"
        + settings.telegram_bot_token
        + "/sendMessage"
    )
    payload = urllib.parse.urlencode(
        {"chat_id": settings.telegram_chat_id, "text": message}
    ).encode()
    request = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return 200 <= response.status < 300
    except Exception:
        logger.exception("Telegram notification failed.")
        return False

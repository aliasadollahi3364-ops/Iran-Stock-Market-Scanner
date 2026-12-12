"""Read-only ingestion of explicitly configured official RSS/Atom feeds."""
from __future__ import annotations

import hashlib
import logging
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

from app.config import get_settings
from app.storage import connect
from app.news_analysis import analyze_news_tone

logger = logging.getLogger(__name__)
USER_AGENT = "IranStockHunter/1.0 (+read-only official disclosure monitor)"
ALLOWED_HOSTS = {"codal.ir", "www.codal.ir", "tsetmc.com", "www.tsetmc.com"}
MEDIA_HOSTS = {
    "irna": {"irna.ir", "www.irna.ir"},
    "mehr": {"mehrnews.com", "www.mehrnews.com"},
}


def _allowed_feed_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and host in ALLOWED_HOSTS


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(element: ET.Element, names: set[str]) -> str:
    for child in element.iter():
        if _local_name(child.tag) in names and child.text:
            return child.text.strip()
    return ""


def parse_feed(xml_text: str, source_type: str, source_url: str) -> list[dict]:
    """Parse RSS 2.0 or Atom entries; never infer a ticker from arbitrary prose."""
    root = ET.fromstring(xml_text)
    entries = [node for node in root.iter() if _local_name(node.tag) in {"item", "entry"}]
    parsed = []
    for entry in entries[:100]:
        title = _child_text(entry, {"title"})
        summary = _child_text(entry, {"description", "summary", "content"})
        link = ""
        for child in entry.iter():
            if _local_name(child.tag) == "link":
                link = child.attrib.get("href", "") or (child.text or "").strip()
                if link:
                    break
        published = _child_text(entry, {"pubdate", "published", "updated", "date"})
        if not title:
            continue
        identity = link or (title + "|" + published)
        item_id = hashlib.sha256((source_type + "|" + identity).encode("utf-8")).hexdigest()
        parsed.append({
            "item_id": item_id,
            "source_type": source_type,
            "source_url": source_url,
            "title": title[:500],
            "summary": summary[:4000],
            "link": link[:2000],
            "published_at": published[:120],
            "classification": (
                "official_disclosure" if source_type == "codal"
                else "official_supervisor_feed" if source_type == "supervisor"
                else "media_report_not_official"
            ),
        })
    return parsed


def fetch_official_feed(source_type: str, url: str, timeout: int = 10) -> list[dict]:
    if source_type not in {"codal", "supervisor"} or not _allowed_feed_url(url):
        raise ValueError("Only HTTPS feeds hosted on codal.ir or tsetmc.com are allowed.")
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
        timeout=timeout,
        allow_redirects=False,
    )
    status_code = getattr(response, "status_code", 200)
    if isinstance(status_code, int) and 300 <= status_code < 400:
        raise ValueError("Official feed redirects are rejected by safety policy.")
    response.raise_for_status()
    if len(response.content) > 2_000_000:
        raise ValueError("Official feed response exceeded the 2 MB safety limit.")
    return parse_feed(response.text, source_type, url)


def fetch_media_feed(source_name: str, url: str, timeout: int = 10) -> list[dict]:
    allowed = MEDIA_HOSTS.get(source_name)
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not allowed or parsed.scheme != "https" or host not in allowed:
        raise ValueError("Media feed host does not match its configured source.")
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
        timeout=timeout,
        allow_redirects=False,
    )
    status_code = getattr(response, "status_code", 200)
    if isinstance(status_code, int) and 300 <= status_code < 400:
        raise ValueError("Media feed redirects are rejected by safety policy.")
    response.raise_for_status()
    if len(response.content) > 2_000_000:
        raise ValueError("Media feed response exceeded the 2 MB safety limit.")
    return parse_feed(response.text, f"media_{source_name}", url)


def poll_configured_official_feeds() -> dict:
    settings = get_settings()
    feeds = [
        ("official", "codal", settings.codal_rss_url),
        ("official", "supervisor", settings.supervisor_rss_url),
    ]
    for configured in str(settings.media_rss_urls or "").split(";"):
        if "=" not in configured:
            continue
        source_name, url = configured.split("=", 1)
        feeds.append(("media", source_name.strip().lower(), url.strip()))
    fetched = stored = errors = 0
    now = datetime.now(timezone.utc).isoformat()
    for feed_kind, source_type, url in feeds:
        if not url:
            continue
        try:
            items = (
                fetch_media_feed(source_type, url)
                if feed_kind == "media"
                else fetch_official_feed(source_type, url)
            )
            fetched += len(items)
            with connect() as db:
                for item in items:
                    cursor = db.execute(
                        """
                        INSERT OR IGNORE INTO official_news
                        (item_id, source_type, source_url, title, summary, link, published_at, classification, fetched_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item["item_id"], item["source_type"], item["source_url"],
                            item["title"], item["summary"], item["link"],
                            item["published_at"], item["classification"], now,
                        ),
                    )
                    stored += cursor.rowcount
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            errors += 1
            logger.warning("%s %s feed unavailable: %s", feed_kind, source_type, str(exc)[:300])
    return {
        "status": "ok" if errors == 0 else "partial",
        "configured_feeds": sum(bool(url) for _, _, url in feeds),
        "configured_media_feeds": sum(bool(url) for kind, _, url in feeds if kind == "media"),
        "fetched_items": fetched,
        "new_items_stored": stored,
        "feed_errors": errors,
        "checked_at": now,
        "signals_created": 0,
        "trading_enabled": False,
    }


def get_recent_official_news(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    with connect() as db:
        rows = db.execute(
            """
            SELECT source_type, title, summary, link, published_at,
                   classification, fetched_at
            FROM official_news ORDER BY fetched_at DESC, rowid DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        symbols = [
            row["symbol"] for row in db.execute(
                "SELECT symbol FROM watchlist ORDER BY symbol"
            ).fetchall()
        ]
    items = []
    for row in rows:
        item = dict(row)
        item["analysis"] = analyze_news_tone(item, symbols)
        items.append(item)
    return {
        "count": len(items),
        "items": items,
        "analysis_policy": "Text tone only; no automatic trade signals or buy/sell conclusions.",
    }

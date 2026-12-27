"""The person's News, as the heartbeat reads them: what is unread and newly published.

Read through the News section's own window (``news/window``, the feed's reading): the
person's sources, their curation, their favourite categories, words ready to be read. What
this reader adds is what a notification needs — only what is still unread, only what
appeared in the last hours (``HEARTBEAT_CONTEXT_NEWS_HOURS``), a handful of titles
(``HEARTBEAT_CONTEXT_NEWS_MAX``) beside the window's exact count.

Titles and source names are third parties' words: the context renders them as external
content. Local records alone (ADR-414): no source is read, nothing is prepared or
translated, no model is asked.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from src.core.constants import HEARTBEAT_CONTEXT_NEWS_HOURS, HEARTBEAT_CONTEXT_NEWS_MAX
from src.core.i18n import normalize_language
from src.core.time_utils import now_utc
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.heartbeat.context_sources import format_utc_datetime, resolve_user_tz
from src.domains.news.snapshot import news_snapshot
from src.domains.news.window import follows_a_source, read_window
from src.domains.shared.consultation_surfaces import SourceNotOpened


async def fetch_news_context(user_id: UUID, user: Any, settings: Any) -> dict[str, Any] | None:
    """The newest unread articles of the person's sources, and how many there are.

    Args:
        user_id: Whose News.
        user: User model: their language (the titles' words) and the clock hours are told on.
        settings: Application settings (unused: the reader asks the switch at call time).

    Returns:
        ``unread`` (the window's exact count), ``hours`` (the window) and ``headlines``
        (title, source, publication on the person's clock, and ``figure_to_check`` when the
        title holds a figure in doubt), or None with nothing new.

    Raises:
        SourceNotOpened: News are switched off (the operator's switch, read at call time —
            ADR-280), or the person follows no source: there is no feed to open, and no
            consultation is filed.
    """
    if not await is_capability_enabled(PlatformCapability.NEWS):
        raise SourceNotOpened("switched_off")
    now = now_utc()
    async with news_snapshot() as db:
        page = (
            await read_window(
                db,
                user_id,
                language=normalize_language(getattr(user, "language", None)),
                now=now,
                since=now - timedelta(hours=HEARTBEAT_CONTEXT_NEWS_HOURS),
                limit=HEARTBEAT_CONTEXT_NEWS_MAX,
                unread_only=True,
            )
            if await follows_a_source(db, user_id)
            else None
        )
    if page is None:
        # Said once the session is closed: whatever crosses the session's door rolls it
        # back and is counted (`db_transaction_rollback_total`), at every tick.
        raise SourceNotOpened("no_source")
    zone = resolve_user_tz(user)
    headlines = [
        {
            "title": item.title,
            "source": item.source_label,
            # An undated article is placed by its first observation, as the window does.
            "published": format_utc_datetime(item.published_at or item.first_seen_at, zone),
            **({"figure_to_check": True} if "title" in item.figures_to_check else {}),
        }
        for item in page.items
        if item.title
    ]
    if not headlines:
        return None
    return {"unread": page.total, "hours": HEARTBEAT_CONTEXT_NEWS_HOURS, "headlines": headlines}


__all__ = ["fetch_news_context"]

"""A WINDOW of the person's News: the articles of their sources that appeared since an instant.

One reading for whoever reads a window on the person's behalf — the feed (ADR-422) and the
heartbeat. The selection is the PERSON's, never the reader's:

- their subscriptions and their curation, which the page applies to every reader;
- their favourite categories when they chose some and their categories are switched on —
  otherwise every article of their sources. A category switch asked with no favourite
  matches nothing (``query_filters``), so the condition is written here, once;
- words READY: an article still awaiting its translation joins a window once it can be read.

A reader chooses only its own bound and whether it keeps to what is still unread. Local
records alone: no source is read, nothing is prepared, no model is asked.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.models import NewsSubscription
from src.domains.news.preferences import NewsPreferencesRepository, effective_preferences
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsPage, NewsQuery


async def follows_a_source(db: AsyncSession, owner: UUID) -> bool:
    """Whether the person follows at least one source: without one there is no feed to read.

    Args:
        db: The caller's short session.
        owner: The account.

    Returns:
        True when a subscription of theirs exists.
    """
    return bool(await db.scalar(select(exists().where(NewsSubscription.user_id == owner))))


async def read_window(
    db: AsyncSession,
    owner: UUID,
    *,
    language: str,
    now: datetime,
    since: datetime,
    limit: int,
    unread_only: bool = False,
) -> NewsPage:
    """The readable articles of a window, the newest first, with their exact total.

    Args:
        db: The caller's ``news_snapshot`` session, never held over a wait.
        owner: The account.
        language: The person's application language: the words are read in it.
        now: The snapshot instant.
        since: The window's start — published from then on, or first observed for an
            undated article.
        limit: How many articles the reader takes at most; the total stays exact.
        unread_only: Keep to what the person has not read.

    Returns:
        The page of the person's own selection for that window.
    """
    preferences = effective_preferences(await NewsPreferencesRepository(db).read(owner))
    return await read_news_page(
        db,
        owner,
        NewsQuery(
            my_categories=preferences.categories_enabled and bool(preferences.favourite_categories),
            read="unread" if unread_only else "all",
            translation="ready",
            limit=limit,
        ),
        language=language,
        now=now,
        since=since,
    )


__all__ = ["follows_a_source", "read_window"]

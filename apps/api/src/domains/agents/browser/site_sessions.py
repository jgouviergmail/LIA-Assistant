"""The sign-ins the person kept, per site: kept, loaded where the agent goes, forgotten (ADR-403).

Every statement filters on the account. A kept sign-in is loaded into a task's browser only when
the agent navigates to its site and the context holds no cookie of that site yet: a sign-in the
site renewed in this context is never overwritten by an older one. An expired one is never
loaded. What it holds is encrypted at rest and never exported (``user_data_map``).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.core.config import settings
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.agents.browser.site_session_models import BrowserSiteSession
from src.infrastructure.browser.post_net import site_of
from src.infrastructure.browser.takeover import cookies_from, restore_site_cookies, site_cookies
from src.infrastructure.database.session import get_db_context

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


async def keep(user_id: UUID, context: BrowserContext, url: str) -> bool:
    """Keep the sign-in the person just made: the cookies of ``url``'s site, encrypted.

    Args:
        user_id: Whose sign-in.
        context: The browser context they signed in in.
        url: The page they let go on.

    Returns:
        Whether there was anything to keep.
    """
    site = site_of(url)
    cookies = await site_cookies(context, site)
    if not site or not cookies:
        return False
    now = datetime.now(UTC)
    values = {
        "user_id": user_id,
        "site": site,
        "cookies_encrypted": encrypt_data(json.dumps(cookies)),
        "expires_at": now + timedelta(days=settings.browser_site_session_days),
        "last_used_at": None,
    }
    statement = pg_insert(BrowserSiteSession).values(**values)
    statement = statement.on_conflict_do_update(
        constraint="uq_browser_site_sessions_user_site",
        set_={
            "cookies_encrypted": statement.excluded.cookies_encrypted,
            "expires_at": statement.excluded.expires_at,
            "updated_at": now,
        },
    )
    async with get_db_context() as db:
        await db.execute(statement)
    logger.info("browser_site_session_kept", cookie_count=len(cookies))
    return True


async def restore(user_id: UUID, context: BrowserContext, url: str) -> bool:
    """Load the sign-in kept for ``url``'s site into ``context``, if it has none of the site yet.

    Args:
        user_id: Whose task.
        context: The task's browser context.
        url: Where the agent is about to go.

    Returns:
        Whether a kept sign-in was loaded.
    """
    site = site_of(url)
    if not site:
        return False
    now = datetime.now(UTC)
    async with get_db_context() as db:
        row = await _alive(db, user_id, site, now)
        if row is None:
            return False
        cookies = cookies_from(json.loads(decrypt_data(row.cookies_encrypted)))
        row_id = row.id
    if not await restore_site_cookies(context, site, cookies):
        return False
    async with get_db_context() as db:
        await db.execute(
            update(BrowserSiteSession)
            .where(BrowserSiteSession.id == row_id, BrowserSiteSession.user_id == user_id)
            .values(last_used_at=now)
        )
    logger.info("browser_site_session_loaded", cookie_count=len(cookies))
    return True


async def kept_sites(db: AsyncSession, user_id: UUID) -> list[BrowserSiteSession]:
    """The account's kept sign-ins, the most recently kept first (the settings list)."""
    result = await db.execute(
        select(BrowserSiteSession)
        .where(BrowserSiteSession.user_id == user_id)
        .order_by(BrowserSiteSession.updated_at.desc(), BrowserSiteSession.id)
    )
    return list(result.scalars().all())


async def forget(db: AsyncSession, user_id: UUID, session_id: UUID) -> bool:
    """Forget one kept sign-in of the account; whether it was the account's."""
    result = await db.execute(
        delete(BrowserSiteSession).where(
            BrowserSiteSession.id == session_id, BrowserSiteSession.user_id == user_id
        )
    )
    # A DELETE returns a CursorResult whose rowcount the generic Result type does not declare
    # (the bookmarks and egress repositories read it the same way).
    return bool(getattr(result, "rowcount", 0))


async def _alive(
    db: AsyncSession, user_id: UUID, site: str, now: datetime
) -> BrowserSiteSession | None:
    result = await db.execute(
        select(BrowserSiteSession).where(
            BrowserSiteSession.user_id == user_id,
            BrowserSiteSession.site == site,
            BrowserSiteSession.expires_at > now,
        )
    )
    return result.scalar_one_or_none()


__all__ = ["forget", "keep", "kept_sites", "restore"]

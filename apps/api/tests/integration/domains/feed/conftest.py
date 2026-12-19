"""Real PostgreSQL for the feed's sources: each source opens committing sessions on the test engine."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import datetime
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.sources import (
    health,
    mail,
    meetings,
    peers,
    reminders,
    routines,
    workboard,
)
from src.domains.feed.sources.base import SourceContext, source_context
from src.domains.users.models import User

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@pytest.fixture
def sessions(monkeypatch: pytest.MonkeyPatch, async_engine: AsyncEngine) -> SessionFactory:
    """Committing sessions on the test database, given to every source module that opens one."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    for module in (health, mail, meetings, peers, reminders, routines, workboard):
        monkeypatch.setattr(module, "get_db_context", session)
    return session


async def context_for(
    sessions: SessionFactory,
    user_id: UUID,
    now: datetime,
    preferences: FeedPreferences | None = None,
) -> SourceContext:
    """The context a source reads for: the committed account, at ``now``."""
    async with sessions() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
        db.expunge(user)
    return source_context(user, preferences or FeedPreferences(), now)

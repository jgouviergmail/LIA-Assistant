"""Real PostgreSQL for the Media section's suites: committing sessions, empty tables."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.media import title_match_pass, tv_guide, tv_ingestion

_TABLES = (
    "media_title_matches, media_tv_broadcasts, media_tv_channels, media_tv_generations, "
    "media_tv_sources, media_watchlist"
)


@pytest.fixture
async def sessions(
    monkeypatch: pytest.MonkeyPatch, async_engine: AsyncEngine
) -> AsyncIterator[AsyncEngine]:
    """Committing sessions on the test database, and empty media tables around each test.

    Each module opening its own sessions gets them on the test engine, committed at exit
    exactly as ``get_db_context`` commits them for the scheduler leader.
    """

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    async def truncate() -> None:
        async with AsyncSession(async_engine) as db:
            await db.execute(text(f"TRUNCATE {_TABLES} CASCADE"))
            await db.commit()

    for module in (tv_ingestion, title_match_pass, tv_guide):
        monkeypatch.setattr(module, "get_db_context", session)
    await truncate()
    yield async_engine
    await truncate()

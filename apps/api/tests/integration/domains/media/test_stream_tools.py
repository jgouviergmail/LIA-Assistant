"""Assistant writes cross real PostgreSQL transactions, account boundaries and typed keys."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from uuid import UUID

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.i18n_types import Language
from src.domains.agents.media import stream_support
from src.domains.agents.tools import series_tools
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import StreamWork
from src.domains.media.watchlist import keep_work, kept_work_refs
from src.domains.media.works import WorkRef, WorkSnapshot
from tests.helpers.committed_users import commit_owner
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.integration


async def test_series_tool_never_removes_same_number_film_or_another_accounts_record(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = await commit_owner(async_engine, committed_user_ids)
    second = await commit_owner(async_engine, committed_user_ids)
    active: ContextVar[bool] = ContextVar("stream_tool_sql_active", default=False)
    reads: list[WorkRef] = []

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            token = active.set(True)
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
            finally:
                active.reset(token)

    async def detail(ref: WorkRef, *, country: str, language: Language) -> WorkDetail:
        assert not active.get(), "Provider call while a SQL session is held"
        reads.append(ref)
        return WorkDetail(work=StreamWork(ref=ref, title="Source series"))

    monkeypatch.setattr(stream_support, "get_db_context", session)
    monkeypatch.setattr(series_tools, "get_db_context", session)
    monkeypatch.setattr(series_tools, "read_work_detail", detail)
    film = WorkRef(kind="movie", tmdb_id=42)
    series = WorkRef(kind="tv", tmdb_id=42)
    async with session() as db:
        await keep_work(db, first, WorkSnapshot(ref=film, title="Separate film"))
        await keep_work(db, second, WorkSnapshot(ref=series, title="Other account"))
    runtime = make_tool_runtime(user_id=str(first), store=InMemoryStore(), language="fr")
    for _ in range(2):
        output = await series_tools.update_series_watchlist_tool.coroutine(
            tmdb_id=42, keep=True, runtime=runtime
        )
        assert output.success
    assert reads == [series]
    listed = await series_tools.get_series_watchlist_tool.coroutine(runtime=runtime)
    assert listed.structured_data["total"] == 1
    assert list(listed.registry_updates) == ["series_42"]
    assert listed.registry_updates["series_42"].payload["title"] == "Source series"
    for _ in range(2):
        output = await series_tools.update_series_watchlist_tool.coroutine(
            tmdb_id=42, keep=False, runtime=runtime
        )
        assert output.success
    assert reads == [series]
    async with session() as db:
        assert await kept_work_refs(db, first) == [film]
        assert await kept_work_refs(db, second) == [series]

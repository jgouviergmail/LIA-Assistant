"""PostgreSQL itself proves no observation transaction survives into an SSE wait."""

import asyncio
import inspect
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.debug_observation import chat_observation_scope
from src.domains.agents.api import debug_router, run_controls
from src.domains.system_settings import debug_access
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.debug_observation.presence import Lease, PresenceStore
from tests.fixtures.persisted_runtimes import persist_runtime_targets
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


async def test_real_scope_read_releases_its_transaction_before_stream_wait(
    store: PresenceStore,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await db.get(User, target.owner_id)
        assert user is not None
        user.is_superuser = True
        await db.commit()
    # Permission value is fixed; target ownership, revision and session lifecycle are real.
    monkeypatch.setattr(debug_access, "get_debug_panel_enabled", AsyncMock(return_value=True))
    pids: list[int] = []
    real_session = get_db_context

    @asynccontextmanager
    async def measured_session() -> AsyncIterator[AsyncSession]:
        async with real_session() as session:
            pid = await session.scalar(text("SELECT pg_backend_pid()"))
            assert isinstance(pid, int)
            pids.append(pid)
            yield session

    monkeypatch.setattr(run_controls, "get_db_context", measured_session)
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    client_name = f"debug-sql-proof-{uuid4()}"

    def make_store(*, streaming: bool = False) -> PresenceStore:
        return PresenceStore(
            Redis.from_url(url, decode_responses=True, client_name=client_name),
            prefix=store.prefix,
        )

    monkeypatch.setattr(debug_router, "new_store", make_store)
    viewer = Lease(
        str(uuid4()), str(target.owner_id), str(uuid4()), chat_observation_scope(target), True
    )
    await store.change(viewer, "reserve")
    response = await debug_router.observation_events(UUID(viewer.id), viewer.token, user)
    body = response.body_iterator
    assert inspect.isasyncgen(body)
    assert "event: attached" in await anext(body)
    waiting = asyncio.create_task(anext(body))
    try:
        async with asyncio.timeout(3):
            while not any(
                row["name"] == client_name and row["cmd"] == "xread"
                for row in await store.client.client_list()
            ):
                await asyncio.sleep(0.005)
        assert pids and not waiting.done()
        async with async_engine.connect() as control:
            # Counterexample: this intentionally open transaction must be visible to the oracle.
            own_pid = await control.scalar(text("SELECT pg_backend_pid()"))
            async with async_engine.connect() as probe:
                states = (
                    await probe.execute(
                        text(
                            "SELECT pid, state, xact_start FROM pg_stat_activity "
                            "WHERE pid = ANY(:pids)"
                        ),
                        {"pids": [*pids, own_pid]},
                    )
                ).all()
                own = [row for row in states if row.pid == own_pid]
                assert len(own) == 1 and own[0].state == "idle in transaction"
                assert own[0].xact_start is not None
                assert all(row.xact_start is None for row in states if row.pid in pids)
    finally:
        waiting.cancel()
        await asyncio.gather(waiting, return_exceptions=True)
        await body.aclose()
    assert await store.read(viewer.member) is None
    assert not [r for r in await store.client.client_list() if r["name"] == client_name]

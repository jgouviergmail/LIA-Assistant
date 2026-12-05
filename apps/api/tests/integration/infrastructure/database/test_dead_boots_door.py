"""A death is attested only by a worker whose own life is attested and settled (ADR-378 amendment 2026-12-04).

On real PostgreSQL. A server restart frees every liveness lock at once: a worker that read
another boot's free lock before that boot had the time to take it back would free a
living worker's work. So ``dead_boots`` attests nothing while this process holds no lock,
has not held it for its settle time, or the server does not attest that lock in the same
transaction; and the holder takes a lost lock back at once, while a question nobody
answered leaves the lock exactly as it was.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import WORKER_LIVENESS_LOCK_SPACE
from src.core.worker_identity import WORKER_BOOT_ID
from src.infrastructure.database.worker_liveness import WorkerLiveness, dead_boots
from tests.fixtures.worker_liveness import database_url_of, living, sessions_on

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)


async def read_dead(engine: AsyncEngine, *boots: UUID) -> frozenset[UUID]:
    async with AsyncSession(engine) as db:
        dead = await dead_boots(db, boots)
        await db.rollback()
    return dead


async def backend_of(engine: AsyncEngine, boot: UUID) -> int | None:
    """The server process whose session holds ``boot``'s lock, if any."""
    async with AsyncSession(engine) as db:
        key = await db.scalar(text("SELECT hashtext(:boot)"), {"boot": str(boot)})
        assert key is not None
        pid = await db.scalar(
            text(
                "SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND granted "
                "AND objsubid = 2 AND classid = CAST(:space AS oid) "
                "AND objid = CAST(:key AS oid)"
            ),
            {"space": WORKER_LIVENESS_LOCK_SPACE, "key": key % 2**32},
        )
    return int(pid) if pid is not None else None


async def end_session_of(engine: AsyncEngine, boot: UUID) -> int:
    """End the session holding ``boot``'s lock, as a restarted server does; wait until free."""
    pid = await backend_of(engine, boot)
    assert pid is not None
    async with AsyncSession(engine) as db:
        await db.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
        await db.commit()
    async with asyncio.timeout(10):
        while await backend_of(engine, boot) is not None:
            await asyncio.sleep(0.02)
    return pid


async def test_a_worker_without_its_own_holder_attests_no_death(async_engine: AsyncEngine) -> None:
    assert await read_dead(async_engine, uuid4()) == frozenset()


async def test_a_holder_not_yet_settled_attests_no_death(async_engine: AsyncEngine) -> None:
    url = database_url_of(async_engine)
    async with living(url, WORKER_BOOT_ID, settle_seconds=0.4):
        gone = uuid4()
        assert await read_dead(async_engine, gone) == frozenset()
        await asyncio.sleep(0.5)
        assert await read_dead(async_engine, gone) == {gone}


async def test_once_settled_a_free_lock_reads_dead_and_a_held_one_alive(
    async_engine: AsyncEngine,
) -> None:
    url = database_url_of(async_engine)
    gone, alive = uuid4(), uuid4()
    async with living(url, WORKER_BOOT_ID, settle_seconds=0.0), living(url, alive):
        assert await read_dead(async_engine, gone, alive, WORKER_BOOT_ID) == {gone}


async def test_a_worker_whose_own_lock_the_server_reports_free_attests_no_death(
    async_engine: AsyncEngine,
) -> None:
    """Its holder still believes it holds the lock: the server's reading decides."""
    url = database_url_of(async_engine)
    async with living(url, WORKER_BOOT_ID, settle_seconds=0.0) as holder:
        await end_session_of(async_engine, WORKER_BOOT_ID)
        assert holder.held and holder.settled
        assert await read_dead(async_engine, uuid4()) == frozenset()


async def test_switched_off_no_death_is_attested(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = database_url_of(async_engine)
    async with living(url, WORKER_BOOT_ID, settle_seconds=0.0):
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)
        assert await read_dead(async_engine, uuid4()) == frozenset()


async def test_a_lock_the_server_reports_free_is_taken_back_at_once_and_settles_anew(
    async_engine: AsyncEngine,
) -> None:
    url = database_url_of(async_engine)
    boot = uuid4()
    async with living(
        url, boot, settle_seconds=0.3, probe_sessions=sessions_on(async_engine)
    ) as holder:
        await asyncio.sleep(0.35)
        assert holder.settled
        lost = await end_session_of(async_engine, boot)
        assert await holder.check()
        taken = await backend_of(async_engine, boot)
        assert taken is not None and taken != lost
        assert not holder.settled
        await asyncio.sleep(0.35)
        assert holder.settled


async def test_a_question_nobody_answers_leaves_the_lock_exactly_as_it_was(
    async_engine: AsyncEngine,
) -> None:
    """A frozen loop or a slow server never ends the session — hence never frees the lock."""

    @asynccontextmanager
    async def unanswered() -> AsyncIterator[AsyncSession]:
        raise TimeoutError
        yield  # pragma: no cover — the question was never answered

    boot = uuid4()
    holder = WorkerLiveness(
        boot, database_url_of(async_engine), check_seconds=3600.0, probe_sessions=unanswered
    )
    holder.start()
    try:
        async with asyncio.timeout(10):
            while not holder.held:
                await asyncio.sleep(0.01)
        held_by = await backend_of(async_engine, boot)
        assert await holder.check()
        assert await backend_of(async_engine, boot) == held_by
    finally:
        await holder.stop()
    assert await backend_of(async_engine, boot) is None

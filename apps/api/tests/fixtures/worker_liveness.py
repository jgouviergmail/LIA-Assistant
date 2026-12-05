"""A worker boot's life and death the way PostgreSQL sees them, for liveness tests.

``living`` holds a boot's liveness lock for a block, as a running worker does; leaving the
block ends its session, and PostgreSQL reads the boot dead — as after a SIGKILL
(``test_orphan_recovery_process`` kills a real process). ``attester`` holds THIS
process's own lock, settled at once, so the process may attest other boots' deaths
(``worker_liveness.dead_boots``); without it, it attests none.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.worker_identity import WORKER_BOOT_ID
from src.infrastructure.database.worker_liveness import SessionFactory, WorkerLiveness

#: Never checked again on its own during a test: each check is the test's to make.
NO_PERIODIC_CHECK = 3600.0


def database_url_of(engine: AsyncEngine) -> str:
    """The engine's URL with its password, as a holder connects with it."""
    return engine.url.render_as_string(hide_password=False)


def sessions_on(engine: AsyncEngine) -> SessionFactory:
    """Short committed transactions on ``engine``, as the application's pool gives them."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    return session


@asynccontextmanager
async def living(
    database_url: str,
    boot: UUID,
    *,
    settle_seconds: float | None = None,
    probe_sessions: SessionFactory | None = None,
) -> AsyncIterator[WorkerLiveness]:
    """A boot alive for as long as the block lasts: its session holds its lock."""
    holder = WorkerLiveness(
        boot,
        database_url,
        check_seconds=NO_PERIODIC_CHECK,
        settle_seconds=settle_seconds,
        probe_sessions=probe_sessions,
    )
    holder.start()
    try:
        async with asyncio.timeout(10):
            while not holder.held:
                await asyncio.sleep(0.01)
        yield holder
    finally:
        await holder.stop()


@pytest.fixture
async def attester(async_engine: AsyncEngine) -> AsyncIterator[WorkerLiveness]:
    """This process's own holder, settled at once: it may attest other boots' deaths."""
    async with living(
        database_url_of(async_engine),
        WORKER_BOOT_ID,
        settle_seconds=0.0,
        probe_sessions=sessions_on(async_engine),
    ) as holder:
        yield holder

"""The MCP OAuth flow's credential read survives its transport's cancellation, on PostgreSQL.

Production, 2026-11-19 (18:00 UTC): a Lunch Flow session ended on « Error
parsing SSE message », the MCP SDK cancelled its transport's AnyIO task group
while ``MCPOAuth2Auth`` was reading the stored credentials from inside it, and
SQLAlchemy logged « Exception terminating connection » with ``CancelledError:
Cancelled via cancel scope … by <Task … _handle_message>`` — AnyIO re-delivers a
cancellation at every await, so even the termination of the connection was cut.
The garbage collector reclaimed a connection nobody had checked in two seconds
later. The same sequence, replayed on the dev database with this flow, failed
20 times out of 20. Proven here with asyncpg and a production-shaped pool
(``AsyncAdaptedQueuePool``, pre-ping), which the unit doubles cannot hold.
"""

from __future__ import annotations

import gc
import logging
from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import anyio
import httpx2
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import QueuePool

from src.infrastructure.database import session as session_module
from src.infrastructure.database.session import get_db_context
from src.infrastructure.mcp.auth import MCPOAuth2Auth

pytestmark = pytest.mark.integration

#: The credentials read is held in flight this long, so the cancellation lands inside it.
READ_SECONDS = 0.25
#: Cancellation instants spread over the read (checkout, query, commit, close).
CANCEL_AFTER_SECONDS = (0.03, 0.08, 0.15, 0.2)


class _PoolRecords(logging.Handler):
    """What SQLAlchemy's pool logs (it logs through the standard library, not structlog)."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def pool_records() -> Iterator[_PoolRecords]:
    handler = _PoolRecords()
    pool_logger = logging.getLogger("sqlalchemy.pool")
    previous_level = pool_logger.level
    pool_logger.addHandler(handler)
    pool_logger.setLevel(logging.WARNING)
    yield handler
    pool_logger.removeHandler(handler)
    pool_logger.setLevel(previous_level)


@pytest_asyncio.fixture
async def pooled_engine(
    test_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncEngine]:
    """``get_db_context()`` served by a real pool shaped like production's."""
    engine = create_async_engine(
        test_database_url, pool_size=1, max_overflow=0, pool_pre_ping=True, pool_timeout=5
    )
    monkeypatch.setattr(
        session_module,
        "AsyncSessionLocal",
        async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False),
    )
    yield engine
    await engine.dispose()


def _checked_out(engine: AsyncEngine) -> int:
    pool = engine.pool
    assert isinstance(pool, QueuePool)
    return pool.checkedout()


async def _read_credentials() -> dict[str, str]:
    """``load_user_mcp_creds``' shape: one session through the real door, held in flight."""
    async with get_db_context() as db:
        await db.execute(text(f"SELECT pg_sleep({READ_SECONDS})"))
    return {"access_token": "token", "refresh_token": "refresh"}


async def _never(*_args: object) -> None:
    raise AssertionError("nothing is written on a request that was never answered")


async def test_a_cancelled_transport_never_costs_the_pool_a_connection(
    pooled_engine: AsyncEngine, pool_records: _PoolRecords
) -> None:
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200))
    held_before_gc: list[int] = []
    for delay in CANCEL_AFTER_SECONDS:
        auth = MCPOAuth2Auth(
            server_id=uuid4(),
            get_creds_fn=_read_credentials,
            update_creds_fn=_never,
            mark_auth_required_fn=_never,
            token_endpoint="https://auth.example.invalid/token",
        )
        gc.disable()  # what the pool holds is read before any collection could hand it back
        try:
            async with httpx2.AsyncClient(transport=transport, auth=auth) as client:
                async with anyio.create_task_group() as group:
                    group.start_soon(client.post, "https://mcp.example.invalid/mcp")
                    await anyio.sleep(delay)
                    group.cancel_scope.cancel()
            held_before_gc.append(_checked_out(pooled_engine))
        finally:
            gc.enable()

    assert pool_records.messages == []
    assert held_before_gc == [0] * len(CANCEL_AFTER_SECONDS)

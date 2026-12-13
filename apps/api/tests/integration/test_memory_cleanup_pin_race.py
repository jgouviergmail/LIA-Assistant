"""A pin or a recall committed while the nightly statement waits withdraws that fact.

Forgetting is one statement (``forget_passing_facts``, ADR-415): no selection can go
stale between a read and a write. What remains is the row lock. A writer that holds a
fact's row when the statement reaches it makes the statement wait; once the writer
commits, PostgreSQL reads the committed row and checks the statement's conditions
again. A fact pinned, recalled or made a directive in the meantime is not forgotten;
a change the conditions do not read leaves it to fade.

Two connections on real PostgreSQL: the outcome is the database's, not a double's.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.memories.forgetting import forget_passing_facts
from src.domains.memories.models import Memory
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_WAITING_ON_A_ROW = text(
    "SELECT count(*) FROM pg_stat_activity "
    "WHERE wait_event_type = 'Lock' AND query ILIKE 'UPDATE memories%'"
)


async def _until_the_statement_waits(engine: AsyncEngine) -> None:
    """Return once a backend waits on a lock to update ``memories``.

    Each look is a transaction of its own: PostgreSQL freezes what
    ``pg_stat_activity`` shows for the length of a transaction, so a probe that stayed
    in one would keep reading the instant of its first look.
    """
    async with engine.connect() as connection:
        probe = await connection.execution_options(isolation_level="AUTOCOMMIT")
        for _ in range(500):
            if await probe.scalar(_WAITING_ON_A_ROW):
                return
            await asyncio.sleep(0.02)
    raise AssertionError("the statement never waited on the writer's row lock")


async def _an_old_passing_fact(engine: AsyncEngine, owner: UUID) -> UUID:
    async with AsyncSession(engine) as db:
        row = Memory(
            user_id=owner,
            content="An old passing fact",
            category="event",
            pinned=False,
            char_count=19,
            created_at=datetime.now(UTC) - timedelta(days=400),
        )
        db.add(row)
        await db.flush()
        identity = row.id
        await db.commit()
        return identity


def _change(intervention: str) -> dict[str, object]:
    """What the writer changes; the instant of a recall is read when the test runs."""
    return {
        # The conditions do not read a nuance: the fact is left to fade.
        "unrelated": {"usage_nuance": "held by a writer"},
        "pinned": {"pinned": True},
        "recalled": {"usage_count": 1, "last_accessed_at": datetime.now(UTC)},
        "made_a_directive": {"category": "procedural"},
    }[intervention]


@pytest.mark.parametrize(
    ("intervention", "fades"),
    [("unrelated", True), ("pinned", False), ("recalled", False), ("made_a_directive", False)],
)
async def test_what_a_writer_commits_while_the_statement_waits_is_read(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    intervention: str,
    fades: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await _an_old_passing_fact(async_engine, owner)
    change = _change(intervention)

    async with AsyncSession(async_engine) as writer, AsyncSession(async_engine) as nightly:
        # The writer holds the row: its change is not committed yet.
        await writer.execute(
            update(Memory)
            .where(Memory.id == identity)
            .values(change)
            .execution_options(synchronize_session=False)
        )
        statement = asyncio.create_task(forget_passing_facts(nightly))
        try:
            await _until_the_statement_waits(async_engine)
        finally:
            # Whatever the probe saw, the writer lets go and the statement ends before
            # its session closes: a session is never closed under a task still using it.
            await writer.commit()
            forgotten = await statement
        await nightly.commit()

    assert ((owner, "event") in forgotten) is fades
    async with AsyncSession(async_engine) as db:
        stored = await db.scalar(select(Memory).where(Memory.id == identity))
    assert stored is not None
    assert stored.forgotten is fades
    assert (stored.invalidated_at is not None) is fades

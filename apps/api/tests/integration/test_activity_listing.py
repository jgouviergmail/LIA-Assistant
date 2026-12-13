"""Timeline filters and pool boundaries proved against real source rows."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.activity.fetchers import fetch_memories, fetch_open_loops
from src.domains.memories.models import Memory
from src.domains.open_loops.models import OpenLoop
from src.domains.shared.provenance import ProvenanceReference
from src.domains.users.models import User

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 1, tzinfo=UTC)


async def test_created_and_closed_loops_get_independent_ordered_pools(
    async_session: AsyncSession,
    test_user: User,
) -> None:
    """A recently closed old loop must not evict a recently created loop."""
    old = OpenLoop(
        id=uuid4(),
        user_id=test_user.id,
        subject="Old, closed today",
        direction="user_owes",
        status="closed",
        created_at=NOW - timedelta(days=20),
        updated_at=NOW,
    )
    recent = OpenLoop(
        id=uuid4(),
        user_id=test_user.id,
        subject="Created yesterday",
        direction="user_owes",
        status="closed",
        created_at=NOW - timedelta(days=1),
        updated_at=NOW - timedelta(hours=1),
    )
    async_session.add_all([old, recent])
    await async_session.flush()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    with patch("src.domains.activity.fetchers.get_db_context", session):
        bundles = await fetch_open_loops(
            user_id=test_user.id, since=NOW - timedelta(days=30), cap=1
        )
    by_kind = {bundle.kind: bundle for bundle in bundles}
    assert by_kind["open_loop_created"].events[0].ref_id == str(recent.id)
    assert by_kind["open_loop_closed"].events[0].ref_id == str(old.id)
    assert all(bundle.total == 2 and bundle.truncated for bundle in bundles)


async def test_the_timeline_shows_what_lia_learned_and_what_faded_never_the_person_s_acts(
    async_session: AsyncSession,
    test_user: User,
) -> None:
    """LIA's own acts on the memory (ADR-415), told apart on real rows.

    A fact is LIA's when its extraction pointed it at a conversation; what the person
    wrote carries no such pointer. A learned fact a correction retired is no longer
    shown as learned, and a corrected fact is never shown as faded.
    """
    other = User(
        email=f"activity-{uuid4().hex[:6]}@example.com",
        hashed_password="x",
        is_active=True,
        is_superuser=False,
        full_name="Another Account",
    )
    async_session.add(other)
    await async_session.flush()
    yesterday = NOW - timedelta(days=1)

    def memory(owner: User, content: str, **fields: object) -> Memory:
        values: dict[str, object] = {
            "category": "event",
            "pinned": False,
            "created_at": NOW - timedelta(days=2),
            **fields,
        }
        return Memory(id=uuid4(), user_id=owner.id, content=content, **values)

    learned = memory(test_user, "learned from a conversation")
    written = memory(test_user, "written by the person")
    corrected = memory(test_user, "learned then corrected", invalidated_at=yesterday)
    ancient = memory(test_user, "learned long ago", created_at=NOW - timedelta(days=90))
    faded = memory(
        test_user,
        "a passing fact that faded",
        created_at=NOW - timedelta(days=400),
        invalidated_at=yesterday,
        forgotten=True,
    )
    theirs_learned = memory(other, "another account's learned fact")
    theirs_faded = memory(
        other, "another account's faded fact", invalidated_at=yesterday, forgotten=True
    )
    rows = [learned, written, corrected, ancient, faded, theirs_learned, theirs_faded]
    async_session.add_all(rows)
    await async_session.flush()
    async_session.add_all(
        ProvenanceReference(user_id=row.user_id, memory_id=row.id)
        for row in (learned, corrected, ancient, faded, theirs_learned, theirs_faded)
    )
    await async_session.flush()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    with patch("src.domains.activity.fetchers.get_db_context", session):
        bundles = await fetch_memories(user_id=test_user.id, since=NOW - timedelta(days=30), cap=10)

    by_kind = {bundle.kind: bundle for bundle in bundles}
    assert set(by_kind) == {"memory_learned", "memory_forgotten"}
    (was_learned,) = by_kind["memory_learned"].events
    assert (was_learned.ref_id, was_learned.text) == (str(learned.id), learned.content)
    assert was_learned.occurred_at == learned.created_at
    (has_faded,) = by_kind["memory_forgotten"].events
    assert (has_faded.ref_id, has_faded.text) == (str(faded.id), faded.content)
    # Dated when it left the active set, not when it was learned.
    assert has_faded.occurred_at == yesterday
    assert all(bundle.total == 1 and not bundle.truncated for bundle in bundles)

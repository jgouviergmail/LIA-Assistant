"""The daily consolidation compares what changed and loses nothing, on real PostgreSQL (ADR-405).

A pass that compared every pair of an account would cost the square of its store. It
reads the memories not compared yet (``consolidation_checked_at IS NULL``), compares
each with its exact near-duplicates, and stamps it once every pair was examined. A
memory is replaced only by a newer one that says all it said; pinned memories and
directives are deduplicated like any other.
"""

from __future__ import annotations

import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.memories.models import MEMORY_EMBEDDING_DIMENSIONS, Memory
from src.domains.memories.repository import MemoryRepository
from src.domains.memories.service import MemoryService
from src.domains.users.models import User
from src.infrastructure.scheduler import memory_consolidation

pytestmark = pytest.mark.integration


def _vector(*leading: float) -> list[float]:
    """A unit vector whose first components are ``leading``, zeros after."""
    norm = math.sqrt(sum(value * value for value in leading))
    values = [value / norm for value in leading]
    return values + [0.0] * (MEMORY_EMBEDDING_DIMENSIONS - len(values))


_LYON = _vector(1.0, 0.0)
_LYON_AGAIN = _vector(1.0, 0.02)  # cosine similarity ~0.9998
_TEA = _vector(0.0, 1.0)  # orthogonal: similarity 0


@pytest.fixture
def run_on_test_session(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncSession:
    """Every session the job opens is the test's own; no Redis lock; the job switched on."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session
        await async_session.commit()

    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", session)
    monkeypatch.setattr(memory_consolidation, "get_redis_cache", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "memory_consolidation_enabled", True)
    monkeypatch.setattr(settings, "memory_consolidation_similarity_threshold", 0.9)
    monkeypatch.setattr(settings, "memory_consolidation_max_pairs_per_user", 50)
    monkeypatch.setattr(settings, "memory_consolidation_emotional_diff_skip", 5)
    return async_session


async def _add(
    session: AsyncSession,
    user: User,
    content: str,
    vector: list[float],
    *,
    category: str = "personal",
    importance: float = 0.7,
    pinned: bool = True,
) -> Memory:
    row = Memory(
        user_id=user.id,
        content=content,
        category=category,
        importance=importance,
        pinned=pinned,
        char_count=len(content),
        embedding=vector,
    )
    session.add(row)
    await session.commit()
    return row


async def _fresh(session: AsyncSession, identity: UUID) -> Memory:
    row = await session.scalar(
        select(Memory).where(Memory.id == identity).execution_options(populate_existing=True)
    )
    assert row is not None
    return row


async def test_unchecked_rows_are_compared_and_stamped(
    run_on_test_session: AsyncSession, test_user: User
) -> None:
    session = run_on_test_session
    first = await _add(session, test_user, "I live in Lyon", _LYON)
    again = await _add(session, test_user, "I live in Lyon now", _LYON_AGAIN)
    other = await _add(session, test_user, "I drink tea", _TEA)

    stats = await memory_consolidation.consolidate_memories()

    assert stats["merges_applied"] == 1 and stats["memories_checked"] == 2
    assert (await _fresh(session, first.id)).superseded_by_id == again.id
    assert (await _fresh(session, again.id)).consolidation_checked_at is not None
    assert (await _fresh(session, other.id)).consolidation_checked_at is not None


async def test_a_memory_that_gained_from_the_one_it_replaced_is_settled_next_time(
    run_on_test_session: AsyncSession, test_user: User
) -> None:
    session = run_on_test_session
    await _add(session, test_user, "I live in Lyon", _LYON, importance=0.9)
    again = await _add(session, test_user, "I live in Lyon now", _LYON_AGAIN, importance=0.5)

    first = await memory_consolidation.consolidate_memories()
    # Every pass opens a session of its own: nothing it read is held for the next one.
    session.expunge_all()
    second = await memory_consolidation.consolidate_memories()

    assert (first["merges_applied"], first["memories_pending"]) == (1, 1)
    assert (second["pairs_found"], second["memories_checked"]) == (0, 1)
    assert (await _fresh(session, again.id)).importance == 0.9


@pytest.mark.parametrize("pinned", [True, False])
async def test_two_facts_that_read_alike_both_stay(
    run_on_test_session: AsyncSession, test_user: User, pinned: bool
) -> None:
    """An allergy is not the other one, and a weekend in March is not the one in May."""
    session = run_on_test_session
    rows = [
        await _add(session, test_user, "I am allergic to peanuts", _LYON, pinned=pinned),
        await _add(session, test_user, "I am allergic to pollen", _LYON_AGAIN, pinned=pinned),
    ]

    stats = await memory_consolidation.consolidate_memories()

    assert (stats["skipped_distinct"], stats["merges_applied"]) == (1, 0)
    for row in rows:
        fresh = await _fresh(session, row.id)
        assert fresh.invalidated_at is None and fresh.consolidation_checked_at is not None


async def test_checked_pairs_are_not_compared_again(
    run_on_test_session: AsyncSession, test_user: User
) -> None:
    session = run_on_test_session
    await _add(session, test_user, "I live in Lyon", _LYON, category="personal")
    await _add(session, test_user, "I live in Lyon now", _LYON_AGAIN, category="event")
    first = await memory_consolidation.consolidate_memories()
    assert first["skipped_categories_differ"] == 1 and first["memories_checked"] == 2

    second = await memory_consolidation.consolidate_memories()

    assert second["pairs_found"] == 0 and second["memories_checked"] == 0


async def test_a_memory_created_during_the_run_stays_unchecked(
    run_on_test_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = run_on_test_session
    await _add(session, test_user, "I live in Lyon", _LYON)
    original = MemoryRepository.get_unchecked_for_consolidation
    late: list[Memory] = []

    async def read_then_create(repo: MemoryRepository, user_id: UUID) -> list[Memory]:
        rows = await original(repo, user_id)
        late.append(await _add(session, test_user, "I drink tea", _TEA))
        return rows

    monkeypatch.setattr(MemoryRepository, "get_unchecked_for_consolidation", read_then_create)

    await memory_consolidation.consolidate_memories()

    assert (await _fresh(session, late[0].id)).consolidation_checked_at is None


async def test_an_edited_checked_memory_is_compared_on_the_next_run(
    run_on_test_session: AsyncSession, test_user: User
) -> None:
    session = run_on_test_session
    lyon = await _add(session, test_user, "I live in Lyon", _LYON)
    tea = await _add(session, test_user, "I drink tea", _TEA)
    first = await memory_consolidation.consolidate_memories()
    assert first["memories_checked"] == 2 and first["merges_applied"] == 0

    service = MemoryService(session, embedder=AsyncMock(return_value=(_LYON_AGAIN, None)))
    await service.update_memory(await _fresh(session, tea.id), content="I live in Lyon now")
    await session.commit()
    second = await memory_consolidation.consolidate_memories()

    assert second["merges_applied"] == 1
    assert (await _fresh(session, lyon.id)).superseded_by_id == tea.id


async def test_pinned_directives_are_deduplicated(
    run_on_test_session: AsyncSession, test_user: User
) -> None:
    session = run_on_test_session
    rule = await _add(session, test_user, "Answer me in French", _LYON, category="procedural")
    again = await _add(
        session, test_user, "Always answer me in French", _LYON_AGAIN, category="procedural"
    )

    stats = await memory_consolidation.consolidate_memories()

    assert stats["merges_applied"] == 1
    assert (await _fresh(session, rule.id)).superseded_by_id == again.id
    assert (await _fresh(session, again.id)).pinned is True


async def test_one_failing_account_does_not_stop_the_others(
    run_on_test_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = run_on_test_session
    peer = User(
        email="peer@example.com",
        hashed_password="not-a-real-hash",
        full_name="Peer",
        is_active=True,
        is_verified=True,
        is_superuser=False,
    )
    session.add(peer)
    await session.commit()
    for user in (test_user, peer):
        await _add(session, user, "I live in Lyon", _LYON, importance=0.9)
        await _add(session, user, "I live in Lyon now", _LYON_AGAIN, importance=0.5)
    original = MemoryRepository.find_near_duplicates

    async def failing_for_the_first(repo: MemoryRepository, *args: Any) -> list[Any]:
        if args[1] == test_user.id:
            raise RuntimeError("simulated failure")
        return await original(repo, *args)

    monkeypatch.setattr(MemoryRepository, "find_near_duplicates", failing_for_the_first)

    stats = await memory_consolidation.consolidate_memories()

    assert stats["accounts_failed"] == 1 and stats["merges_applied"] == 1


async def test_the_stamp_is_not_a_change(
    run_on_test_session: AsyncSession, test_user: User
) -> None:
    """A compared memory keeps its updated_at: the screen shows it, and nothing changed."""
    session = run_on_test_session
    row = await _add(session, test_user, "I drink tea", _TEA)
    before = (await _fresh(session, row.id)).updated_at

    await memory_consolidation.consolidate_memories()

    after = await _fresh(session, row.id)
    assert after.consolidation_checked_at is not None
    assert after.updated_at == before

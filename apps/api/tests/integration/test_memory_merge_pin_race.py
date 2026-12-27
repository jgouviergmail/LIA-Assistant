"""Consolidation must retain a pair member protected or corrected after candidate selection,
and the memory that stays must hold whatever the other one held."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.memories.models import Memory
from src.domains.memories.repository import MemoryRepository
from src.domains.users.models import User
from src.infrastructure.scheduler.memory_consolidation import _apply_merge

pytestmark = pytest.mark.integration


async def test_rejected_pair_does_not_refresh_later_candidates(
    async_session: AsyncSession, test_user: User
) -> None:
    facts = [
        Memory(
            user_id=test_user.id,
            content=text,
            category="personal",
            importance=0.7,
            pinned=False,
            char_count=len(text),
        )
        for text in ("First survivor", "Selected loser", "Second survivor")
    ]
    async_session.add_all(facts)
    await async_session.commit()
    first, loser, second = facts
    await async_session.execute(
        update(Memory)
        .where(Memory.id == loser.id)
        .values(content="Corrected after selection")
        .execution_options(synchronize_session=False)
    )
    await async_session.commit()
    repo = MemoryRepository(async_session)
    assert await _apply_merge(repo, first, loser) is False
    assert await _apply_merge(repo, second, loser) is False


@pytest.mark.parametrize(
    "intervention",
    ["none", "loser_pin", "survivor_pin", "corrected", "used", "procedural"],
)
async def test_merge_keeps_both_memories_when_the_selected_pair_changes(
    async_session: AsyncSession,
    test_user: User,
    intervention: str,
) -> None:
    survivor = Memory(
        user_id=test_user.id,
        content="Surviving fact",
        category="personal",
        importance=0.8,
        pinned=False,
        char_count=14,
    )
    loser = Memory(
        user_id=test_user.id,
        content="Superseded fact",
        category="personal",
        importance=0.7,
        pinned=False,
        char_count=15,
    )
    async_session.add_all([survivor, loser])
    await async_session.commit()
    identity = loser.id
    if intervention != "none":
        selected = survivor.id if intervention == "survivor_pin" else identity
        changes: dict[str, object] = (
            {"pinned": True}
            if intervention.endswith("pin")
            else (
                {"content": "Corrected fact"}
                if intervention == "corrected"
                else (
                    {"category": "procedural"}
                    if intervention == "procedural"
                    else {"usage_count": 1}
                )
            )
        )
        await async_session.execute(
            update(Memory)
            .where(Memory.id == selected)
            .values(changes)
            .execution_options(synchronize_session=False)
        )
        await async_session.commit()
    assert await _apply_merge(MemoryRepository(async_session), survivor, loser) is (
        intervention == "none"
    )
    await async_session.commit()
    current = await async_session.scalar(
        select(Memory).where(Memory.id == identity).execution_options(populate_existing=True)
    )
    assert current is not None
    if intervention == "none":
        assert current.invalidated_at is not None and current.superseded_by_id == survivor.id
    else:
        assert current.invalidated_at is None and current.superseded_by_id is None


async def test_a_pinned_pair_is_merged(async_session: AsyncSession, test_user: User) -> None:
    """ADR-405: the pin protects from forgetting only; a pinned near-duplicate is merged."""
    survivor = Memory(
        user_id=test_user.id,
        content="I live in Lyon",
        category="personal",
        importance=0.8,
        pinned=True,
    )
    loser = Memory(
        user_id=test_user.id,
        content="I live in Lyon.",
        category="personal",
        importance=0.7,
        pinned=True,
    )
    async_session.add_all([survivor, loser])
    await async_session.commit()

    assert await _apply_merge(MemoryRepository(async_session), survivor, loser) is True
    await async_session.commit()

    merged = await async_session.scalar(
        select(Memory).where(Memory.id == loser.id).execution_options(populate_existing=True)
    )
    assert merged is not None and merged.superseded_by_id == survivor.id


@pytest.mark.parametrize(
    ("survivor_pinned", "loser_pinned"), [(False, True), (True, False), (False, False)]
)
async def test_the_survivor_keeps_a_pin_either_memory_had(
    async_session: AsyncSession, test_user: User, survivor_pinned: bool, loser_pinned: bool
) -> None:
    """A merge never unpins: the fact that survives keeps the pin either copy had."""
    survivor = Memory(
        user_id=test_user.id,
        content="Answer me in French",
        category="procedural",
        importance=0.8,
        pinned=survivor_pinned,
    )
    loser = Memory(
        user_id=test_user.id,
        content="Answer me in French.",
        category="procedural",
        importance=0.7,
        pinned=loser_pinned,
    )
    async_session.add_all([survivor, loser])
    await async_session.commit()

    assert await _apply_merge(MemoryRepository(async_session), survivor, loser) is True
    await async_session.commit()

    kept = await async_session.scalar(
        select(Memory).where(Memory.id == survivor.id).execution_options(populate_existing=True)
    )
    assert kept is not None and kept.pinned is (survivor_pinned or loser_pinned)


@pytest.mark.parametrize(
    ("loser_importance", "loser_recalled", "carried"),
    [
        # The older wording weighed more and was recalled since: both are kept.
        (0.9, timedelta(days=1), True),
        # It weighed less and was last recalled before the newer one was even said.
        (0.3, timedelta(days=80), False),
        # Nothing ever recalled it.
        (0.3, None, False),
    ],
)
async def test_the_survivor_keeps_the_weight_and_the_last_recall_of_the_one_it_replaces(
    async_session: AsyncSession,
    test_user: User,
    loser_importance: float,
    loser_recalled: timedelta | None,
    carried: bool,
) -> None:
    """A passing fact fades by its last recall: a merge must not bring that day nearer."""
    now = datetime.now(UTC)
    recalled = now - loser_recalled if loser_recalled else None
    loser = Memory(
        user_id=test_user.id,
        content="I am training for a marathon",
        category="event",
        importance=loser_importance,
        pinned=False,
        created_at=now - timedelta(days=100),
        last_accessed_at=recalled,
    )
    survivor = Memory(
        user_id=test_user.id,
        content="I am training for a marathon in April",
        category="event",
        importance=0.5,
        pinned=False,
        created_at=now - timedelta(days=50),
    )
    async_session.add_all([survivor, loser])
    await async_session.commit()

    assert await _apply_merge(MemoryRepository(async_session), survivor, loser) is True
    await async_session.commit()

    kept = await async_session.scalar(
        select(Memory).where(Memory.id == survivor.id).execution_options(populate_existing=True)
    )
    assert kept is not None
    assert kept.importance == (loser_importance if carried else 0.5)
    assert kept.last_accessed_at == (recalled if carried else None)

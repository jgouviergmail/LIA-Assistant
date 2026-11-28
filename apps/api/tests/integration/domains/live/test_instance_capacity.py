"""Native instance capacity is atomic, survives cache loss and closes only after every join."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.conversation_execution import (
    ExecutionKind,
    ExecutionRevoked,
    LiveCapacityFull,
    ReservedWork,
    RunAdmission,
)
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.live_models import LiveReservation
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _opening(engine: AsyncEngine, owner: UUID) -> ReservedWork:
    """Commit a native opening without contacting a provider or using Redis."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        target = await ConversationCatalogueService(db).ensure_primary(owner)
        admission = await ConversationExecutionRepository(db).admit(
            target,
            run_id=uuid4().hex,
            stream_id=uuid4().hex,
            worker_id=uuid4(),
            kind=ExecutionKind.LIVE,
        )
        assert isinstance(admission, RunAdmission)
        work = await ConversationReservationRepository(db).begin(
            admission, worker_id=uuid4(), purpose="opening"
        )
        await db.commit()
        return work


async def test_two_accounts_race_for_last_slot_and_unknown_work_retains_it(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    first = await _opening(async_engine, await commit_owner(async_engine, committed_user_ids))
    second = await _opening(async_engine, await commit_owner(async_engine, committed_user_ids))
    async with AsyncSession(async_engine) as db:
        previous = await db.scalar(
            select(func.count()).select_from(LiveReservation).where(LiveReservation.capacity_held)
        )
        assert previous is not None
        ceiling = previous + 1

    async def claim(work: ReservedWork) -> bool:
        async with AsyncSession(async_engine) as db:
            try:
                await ConversationReservationRepository(db).claim_capacity(work, maximum=ceiling)
                await db.commit()
            except LiveCapacityFull:
                await db.rollback()
                return False
        return True

    results = await asyncio.wait_for(asyncio.gather(claim(first), claim(second)), timeout=10)
    assert sorted(results) == [False, True]
    winner, loser = (first, second) if results[0] else (second, first)
    async with AsyncSession(async_engine) as db:
        repo = ConversationReservationRepository(db)
        await repo.mark_unknown(winner)
        await repo.release_capacity_when_joined(winner)
        assert not await repo.finish(winner)
        await db.commit()
    assert not await claim(loser)
    async with AsyncSession(async_engine) as db:
        repo = ConversationReservationRepository(db)
        with pytest.raises(ValueError, match="Every outstanding worker"):
            await repo.close_stopped(winner.admission, stopped_workers={uuid4()})
        await db.rollback()
        assert await repo.close_stopped(winner.admission, stopped_workers={winner.worker_id})
        await db.commit()
    assert await claim(loser)
    async with AsyncSession(async_engine) as db:
        repo = ConversationReservationRepository(db)
        await repo.close_failed_opening(loser)
        await db.commit()


async def test_standby_releases_after_last_join_and_two_wakes_cannot_both_claim(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    work = await _opening(async_engine, await commit_owner(async_engine, committed_user_ids))
    async with AsyncSession(async_engine) as db:
        repo = ConversationReservationRepository(db)
        held = await db.scalar(
            select(func.count()).select_from(LiveReservation).where(LiveReservation.capacity_held)
        )
        assert held is not None
        ceiling = held + 1
        await repo.claim_capacity(work, maximum=ceiling)
        await repo.finish(work)
        first = await repo.begin(work.admission, worker_id=uuid4(), purpose="request")
        second = await repo.begin(work.admission, worker_id=uuid4(), purpose="request")
        await repo.release_capacity_when_joined(first)
        await repo.finish(first)
        await db.commit()
        row = await db.get(LiveReservation, work.admission.activity_id)
        assert row is not None and row.capacity_held and row.capacity_release_pending
        await repo.finish(second)
        await db.commit()
        row = await db.get(LiveReservation, work.admission.activity_id)
        assert row is not None and not row.capacity_held
        wake = await repo.begin(work.admission, worker_id=uuid4(), purpose="request")
        other = await repo.begin(work.admission, worker_id=uuid4(), purpose="request")
        await db.commit()

    async def claim_wake(request: ReservedWork) -> bool:
        async with AsyncSession(async_engine) as db:
            try:
                await ConversationReservationRepository(db).claim_capacity(request, maximum=ceiling)
                await db.commit()
            except ExecutionRevoked:
                await db.rollback()
                return False
        return True

    assert sorted(
        await asyncio.wait_for(asyncio.gather(claim_wake(wake), claim_wake(other)), 10)
    ) == [
        False,
        True,
    ]
    async with AsyncSession(async_engine) as db:
        repo = ConversationReservationRepository(db)
        await repo.finish(wake)
        await repo.finish(other)
        closing = await repo.begin_closing(work.admission, worker_id=uuid4())
        await repo.finish(closing)
        await db.commit()
        row = await db.get(LiveReservation, work.admission.activity_id)
        assert row is not None and not row.capacity_held

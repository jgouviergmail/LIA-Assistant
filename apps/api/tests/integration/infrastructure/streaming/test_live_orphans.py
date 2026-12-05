"""Live work left by a dead worker is freed by whoever needs it (ADR-378 amendment 2026-12-04).

On real PostgreSQL and Redis. A contribution is begun through the production repository
by a boot holding its liveness lock; leaving ``living`` ends that session, as a SIGKILL
does. What the reservation becomes then depends on what the dead boot was doing: a
request is closed and the session keeps talking; an opening never handed its session to
anyone, and a closing was asked for — both close the reservation and give its slot back.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.conversation_execution import (
    ExecutionKind,
    ExecutionPhase,
    ExecutionRevoked,
    LiveAdmission,
    ReservationPurpose,
    ReservationWorkPhase,
    ReservedWork,
    RunAdmission,
)
from src.core.conversation_target import ConversationRef
from src.core.orphan_work import OrphanWork
from src.domains.conversations.execution_models import ConversationExecution
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.live_authority import native_admission
from src.domains.conversations.live_models import LiveReservation
from src.domains.conversations.reservation_models import ConversationReservationWork
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)
from src.infrastructure.streaming import live_binding, live_orphans
from src.infrastructure.streaming.reservation_work import release_closed_record
from tests.fixtures.persisted_runtimes import persist_runtime_targets
from tests.fixtures.worker_liveness import attester as attester
from tests.fixtures.worker_liveness import database_url_of, living

# This process attests other boots' deaths, as every running worker does.
pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("attester")]


@pytest.fixture(autouse=True)
async def owners(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[list[UUID]]:
    """Recovery on, its sessions on the test database; nothing a test opened stays open."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    for module in (live_orphans, live_binding):
        monkeypatch.setattr(module, "get_db_context", session)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
    touched: list[UUID] = []
    yield touched
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(LiveReservation).where(LiveReservation.user_id.in_(touched)))
        await db.execute(
            delete(ConversationExecution).where(ConversationExecution.user_id.in_(touched))
        )
        await db.commit()


async def opened(engine: AsyncEngine, target: ConversationRef, owners: list[UUID]) -> LiveAdmission:
    """A Live reservation on ``target``, admitted through the production repository."""
    owners.append(target.owner_id)
    async with AsyncSession(engine) as db:
        admission = await ConversationExecutionRepository(db).admit(
            target,
            run_id=uuid4().hex,
            stream_id=uuid4().hex,
            worker_id=uuid4(),
            kind=ExecutionKind.LIVE,
        )
        await db.commit()
    assert isinstance(admission, RunAdmission)
    return native_admission(admission)


async def contribute(
    engine: AsyncEngine,
    admission: LiveAdmission,
    boot: UUID,
    purpose: ReservationPurpose,
    *,
    capacity: bool = False,
) -> ReservedWork:
    """``boot`` begins a contribution as production does; optionally takes an awake slot."""
    async with AsyncSession(engine) as db:
        repository = ConversationReservationRepository(db)
        work = (
            await repository.begin_closing(admission, worker_id=boot)
            if purpose == "closing"
            else await repository.begin(admission, worker_id=boot, purpose=purpose)
        )
        if capacity:
            await repository.claim_capacity(work, maximum=settings.live_max_concurrent_sessions)
        await db.commit()
    return work


async def left_by_a_dead_boot(
    engine: AsyncEngine,
    admission: LiveAdmission,
    purpose: ReservationPurpose,
    *,
    capacity: bool = False,
) -> ReservedWork:
    """A contribution begun while its boot held its lock; the boot then died unjoined."""
    boot = uuid4()
    async with living(database_url_of(engine), boot):
        return await contribute(engine, admission, boot, purpose, capacity=capacity)


async def reservation(engine: AsyncEngine, admission: LiveAdmission) -> LiveReservation:
    async with AsyncSession(engine) as db:
        row = await db.get(LiveReservation, admission.activity_id)
    assert row is not None
    return row


async def contribution(engine: AsyncEngine, work: ReservedWork) -> ConversationReservationWork:
    async with AsyncSession(engine) as db:
        row = await db.get(ConversationReservationWork, work.id)
    assert row is not None
    return row


async def ordinary_phase(engine: AsyncEngine, admission: LiveAdmission) -> ExecutionPhase:
    async with AsyncSession(engine) as db:
        phase = await db.scalar(
            select(ConversationExecution.phase).where(
                ConversationExecution.id == admission.activity_id
            )
        )
    assert phase is not None
    return ExecutionPhase(phase)


def recovered() -> float:
    return float(lia_orphan_work_recovered_total.labels(work=OrphanWork.LIVE_SESSION)._value.get())


async def test_a_contribution_is_attested_only_while_its_boot_holds_its_lock(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    boot = uuid4()
    unheld = await contribute(async_engine, admission, boot, "request")
    async with living(database_url_of(async_engine), boot):
        held = await contribute(async_engine, admission, boot, "request")
    assert not (await contribution(async_engine, unheld)).liveness_attested
    assert (await contribution(async_engine, held)).liveness_attested


async def test_a_dead_request_is_closed_and_the_session_keeps_talking(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    dead = await left_by_a_dead_boot(async_engine, admission, "request")
    before = recovered()

    assert await live_orphans.release_dead_live_work(target.owner_id) == 1

    assert (await contribution(async_engine, dead)).phase == ReservationWorkPhase.CLOSED
    assert (await reservation(async_engine, admission)).phase == ExecutionPhase.RUNNING
    assert recovered() == before + 1


async def test_a_dead_opening_closes_a_session_nobody_received_and_gives_its_slot_back(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    await left_by_a_dead_boot(async_engine, admission, "opening", capacity=True)
    assert (await reservation(async_engine, admission)).capacity_held

    assert await live_orphans.release_dead_live_work(target.owner_id) == 1

    parent = await reservation(async_engine, admission)
    assert (parent.phase, parent.capacity_held) == (ExecutionPhase.CLOSED, False)
    assert await ordinary_phase(async_engine, admission) == ExecutionPhase.CLOSED


async def test_a_dead_closing_closes_the_session_then_releases_its_record(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    await left_by_a_dead_boot(async_engine, admission, "closing")
    released: list[tuple[UUID, ExecutionPhase]] = []

    async def release(closed: LiveAdmission) -> None:
        released.append((closed.activity_id, (await reservation(async_engine, closed)).phase))
        await release_closed_record(closed)

    monkeypatch.setattr("src.infrastructure.streaming.live_orphans.release_closed_record", release)

    assert await live_orphans.release_dead_live_work(target.owner_id) == 1

    # The record goes after the close is committed, never before (ADR-304).
    assert released == [(admission.activity_id, ExecutionPhase.CLOSED)]


async def test_a_living_contributor_keeps_the_session_its_dead_peer_shared(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    dead = await left_by_a_dead_boot(async_engine, admission, "request")
    peer = uuid4()
    async with living(database_url_of(async_engine), peer):
        alive = await contribute(async_engine, admission, peer, "closing")
        assert await live_orphans.release_dead_live_work(target.owner_id) == 1
        assert (await contribution(async_engine, dead)).phase == ReservationWorkPhase.CLOSED
        assert (await contribution(async_engine, alive)).phase == ReservationWorkPhase.RUNNING
        assert (await reservation(async_engine, admission)).phase == ExecutionPhase.DRAINING


async def test_an_unattested_contribution_keeps_the_operator_path(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    unattested = await contribute(async_engine, admission, uuid4(), "closing")

    assert await live_orphans.release_dead_live_work(target.owner_id) == 0
    assert (await contribution(async_engine, unattested)).phase == ReservationWorkPhase.RUNNING
    assert (await reservation(async_engine, admission)).phase == ExecutionPhase.DRAINING


async def test_a_quarantined_session_whose_unknown_work_died_with_its_boot_closes(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    """An unanswered provider act stays unresolved: closed as the operator would, never replayed."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    dead = await left_by_a_dead_boot(async_engine, admission, "request")
    async with AsyncSession(async_engine) as db:
        await ConversationReservationRepository(db).mark_unknown(dead)
        await db.commit()
    assert (await reservation(async_engine, admission)).phase == ExecutionPhase.RECOVERING

    assert await live_orphans.release_dead_live_work(target.owner_id) == 1
    assert (await reservation(async_engine, admission)).phase == ExecutionPhase.CLOSED


async def test_a_full_instance_gives_back_the_slot_a_dead_opening_held_and_no_more(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "live_max_concurrent_sessions", 2)
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    await left_by_a_dead_boot(async_engine, admission, "opening", capacity=True)

    assert await live_orphans.make_room_for_live() == 0  # a slot is left: nothing is asked
    assert (await reservation(async_engine, admission)).capacity_held

    monkeypatch.setattr(settings, "live_max_concurrent_sessions", 1)
    assert await live_orphans.make_room_for_live() == 1
    assert not (await reservation(async_engine, admission)).capacity_held


async def test_the_former_owner_of_a_closed_contribution_acts_on_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    """A false « dead » interrupts its request; it never publishes into the session."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    dead = await left_by_a_dead_boot(async_engine, admission, "request")
    assert await live_orphans.release_dead_live_work(target.owner_id) == 1
    async with AsyncSession(async_engine) as db:
        repository = ConversationReservationRepository(db)
        with pytest.raises(ExecutionRevoked):
            await repository.require_current(dead)
        await db.rollback()
        assert not await repository.finish(dead)


async def test_the_next_live_start_or_reset_frees_the_dead_work_first(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    """``prepare_live_retirement`` is what a Live start and a reset both run first."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    await left_by_a_dead_boot(async_engine, admission, "opening")

    await live_binding.prepare_live_retirement(target.owner_id)

    assert (await reservation(async_engine, admission)).phase == ExecutionPhase.CLOSED


async def test_switched_off_nothing_is_freed(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    admission = await opened(async_engine, target, owners)
    dead = await left_by_a_dead_boot(async_engine, admission, "request")
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)
    assert await live_orphans.release_dead_live_work(target.owner_id) == 0
    assert await live_orphans.make_room_for_live() == 0
    assert (await contribution(async_engine, dead)).phase == ReservationWorkPhase.RUNNING

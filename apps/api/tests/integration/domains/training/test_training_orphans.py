"""A training slot left by a dead worker is freed before the next run (ADR-378 amendment 2026-12-04).

On real PostgreSQL. A boot reserves through the production code while it holds its
liveness lock; leaving ``living`` ends its session, as a SIGKILL does. The run that needs
the slot frees it first (``router.request_model_run``), with the operator's own
transition — and only an attested slot of a boot the server attests gone.
"""

from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.orphan_work import OrphanWork
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.training import executions
from src.domains.training.controls import TrainingControls
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.executions import Producer, TrainingExecutions
from src.domains.training.recovery import close_stopped_worker, release_dead_producers
from src.domains.training.run_schemas import ActorReply, RunRequest
from src.domains.training.schemas import ControlCommand, CreateAttempt, Preparation
from src.domains.training.service import TrainingService
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)
from tests.fixtures.worker_liveness import attester as attester
from tests.fixtures.worker_liveness import database_url_of, living
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def owners(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[list[UUID]]:
    """Training on; every account a test prepares leaves no slot behind."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
    prepared: list[UUID] = []
    yield prepared
    async with AsyncSession(async_engine) as db:
        # Operational records have no account FK; the test owns these accounts.
        await db.execute(delete(TrainingExecution).where(TrainingExecution.user_id.in_(prepared)))
        await db.commit()


class Practice:
    """A started rehearsal, and the revision its next run must name."""

    def __init__(self, owner: UUID, identity: UUID) -> None:
        self.owner, self.identity, self.revision = owner, identity, 2

    def run(self) -> RunRequest:
        request = RunRequest(
            command_id=uuid4(), revision=self.revision, purpose="actor", text="Not today."
        )
        return request


async def practise(
    engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> Practice:
    owner = await commit_owner(engine, committed_user_ids)
    owners.append(owner)
    async with AsyncSession(engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Practice", goal="Decline extra work"),
            ),
        )
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
    return Practice(owner, grant.resource_id)


async def reserve(engine: AsyncEngine, practice: Practice) -> Producer:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        _, producer = await TrainingExecutions(db).reserve(
            practice.owner, practice.identity, practice.run()
        )
        await db.commit()
    assert producer is not None
    practice.revision += 1
    return producer


async def reserve_as(
    engine: AsyncEngine, practice: Practice, boot: UUID, monkeypatch: pytest.MonkeyPatch
) -> Producer:
    """Reserve through the production code as the worker ``boot`` does."""
    with monkeypatch.context() as patch:
        patch.setattr(executions, "WORKER_BOOT_ID", boot)
        return await reserve(engine, practice)


async def left_by_a_dead_boot(
    engine: AsyncEngine, practice: Practice, monkeypatch: pytest.MonkeyPatch
) -> tuple[Producer, UUID]:
    """A slot reserved while its boot held its lock; the boot then died unjoined."""
    boot = uuid4()
    async with living(database_url_of(engine), boot):
        return await reserve_as(engine, practice, boot, monkeypatch), boot


async def execution(engine: AsyncEngine, identity: UUID) -> TrainingExecution:
    async with AsyncSession(engine) as db:
        row = await db.get(TrainingExecution, identity)
    assert row is not None
    return row


def recovered() -> float:
    return float(lia_orphan_work_recovered_total.labels(work=OrphanWork.TRAINING)._value.get())


async def test_a_reservation_is_attested_only_while_its_boot_holds_its_lock(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    first = await practise(async_engine, committed_user_ids, owners)
    second = await practise(async_engine, committed_user_ids, owners)
    unheld = await reserve(async_engine, first)
    async with living(database_url_of(async_engine), WORKER_BOOT_ID):
        held = await reserve(async_engine, second)
    assert not (await execution(async_engine, unheld.id)).liveness_attested
    assert (await execution(async_engine, held.id)).liveness_attested


@pytest.mark.usefixtures("attester")
async def test_a_slot_left_by_a_dead_boot_is_freed_before_the_next_run(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    practice = await practise(async_engine, committed_user_ids, owners)
    dead, _ = await left_by_a_dead_boot(async_engine, practice, monkeypatch)
    before = recovered()

    assert await release_dead_producers(practice.owner) == 1

    row = await execution(async_engine, dead.id)
    assert (row.phase, row.outcome, row.usage_state) == ("closed", "not_sent", "not_sent")
    assert row.closed_at is not None and row.revoked_at == row.closed_at
    assert row.operator_closed is False  # the server attested it, no operator did
    assert recovered() == before + 1
    await reserve(async_engine, practice)  # the rehearsal runs again


@pytest.mark.usefixtures("attester")
async def test_a_slot_whose_boot_lives_is_never_touched(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    practice = await practise(async_engine, committed_user_ids, owners)
    boot = uuid4()
    async with living(database_url_of(async_engine), boot):
        alive = await reserve_as(async_engine, practice, boot, monkeypatch)
        assert await release_dead_producers(practice.owner) == 0
        with pytest.raises(BaseAPIException):
            await reserve(async_engine, practice)
    assert (await execution(async_engine, alive.id)).closed_at is None


@pytest.mark.usefixtures("attester")
async def test_a_slot_nobody_attested_keeps_the_operator_path(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    practice = await practise(async_engine, committed_user_ids, owners)
    boot = uuid4()
    unattested = await reserve_as(async_engine, practice, boot, monkeypatch)

    assert await release_dead_producers(practice.owner) == 0
    assert (await execution(async_engine, unattested.id)).closed_at is None

    async with AsyncSession(async_engine) as db:
        assert await close_stopped_worker(db, boot, boot) == 1
        await db.commit()
    assert (await execution(async_engine, unattested.id)).operator_closed is True


@pytest.mark.usefixtures("attester")
async def test_a_full_instance_frees_another_accounts_dead_slot_and_no_more(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    left = await practise(async_engine, committed_user_ids, owners)
    asker = await practise(async_engine, committed_user_ids, owners)
    dead, _ = await left_by_a_dead_boot(async_engine, left, monkeypatch)

    monkeypatch.setattr(settings, "training_producers_max", 2)
    assert await release_dead_producers(asker.owner) == 0  # room left: not in the way
    assert (await execution(async_engine, dead.id)).closed_at is None

    monkeypatch.setattr(settings, "training_producers_max", 1)
    assert await release_dead_producers(asker.owner) == 1
    assert (await execution(async_engine, dead.id)).closed_at is not None
    await reserve(async_engine, asker)


@pytest.mark.usefixtures("attester")
async def test_the_former_owner_of_a_freed_slot_sends_and_publishes_nothing(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Even acting as its own boot, a false « dead » is interrupted, never published."""
    practice = await practise(async_engine, committed_user_ids, owners)
    dead, boot = await left_by_a_dead_boot(async_engine, practice, monkeypatch)
    assert await release_dead_producers(practice.owner) == 1
    with monkeypatch.context() as patch:
        patch.setattr(executions, "WORKER_BOOT_ID", boot)
        async with AsyncSession(async_engine) as db:
            with pytest.raises(BaseAPIException):
                await TrainingExecutions(db).dispatch(dead)
            await db.rollback()
            assert not await TrainingExecutions(db).may_continue(dead)
            assert not await TrainingExecutions(db).publish_actor(dead, ActorReply(text="late"))


@pytest.mark.usefixtures("attester")
async def test_switched_off_nothing_is_freed(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    practice = await practise(async_engine, committed_user_ids, owners)
    dead, _ = await left_by_a_dead_boot(async_engine, practice, monkeypatch)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)
    assert await release_dead_producers(practice.owner) == 0
    assert (await execution(async_engine, dead.id)).closed_at is None

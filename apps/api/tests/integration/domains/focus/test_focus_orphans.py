"""A coaching slot left by a dead worker is freed before the next reservation (ADR-378 amendment 2026-12-04).

On real PostgreSQL. A boot reserves through the production code while it holds its
liveness lock; leaving ``living`` ends its session, as a SIGKILL does. The request that
needs the slot frees it first (``coach_router.request_coach``), with the operator's own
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
from src.domains.focus import attempts
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.attempt_schemas import CoachAnswer, CoachRequest
from src.domains.focus.attempts import AttemptReservation, FocusAttempts
from src.domains.focus.recovery import close_stopped_worker, release_dead_producers
from src.domains.focus.schemas import CreateInterval, PrivateContent
from src.domains.focus.service import FocusService
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.users.models import AdminAuditLog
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
    """Coaching on; every account a test prepares leaves no slot behind."""
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "focus_coaching_enabled", True)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
    monkeypatch.setattr(
        "src.domains.system_settings.service.invalidate_setting_cache", _no_cache_to_invalidate
    )
    prepared: list[UUID] = []
    yield prepared
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(FocusExecution).where(FocusExecution.user_id.in_(prepared)))
        await db.execute(
            delete(SystemSetting).where(
                SystemSetting.key == SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED
            )
        )
        await db.execute(delete(AdminAuditLog).where(AdminAuditLog.admin_user_id.in_(prepared)))
        await db.commit()


async def _no_cache_to_invalidate(*_: object) -> None:
    """The tests read the settings table directly."""


async def prepare(
    engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> tuple[UUID, UUID]:
    """An account with one coaching interval."""
    owner = await commit_owner(engine, committed_user_ids)
    owners.append(owner)
    async with AsyncSession(engine) as db:
        grant = await FocusService(db).grant(owner)
        await FocusService(db).create(
            owner,
            CreateInterval(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                content=PrivateContent(intention="Fictional task"),
            ),
        )
        await db.commit()
    return owner, grant.resource_id


def coach() -> CoachRequest:
    return CoachRequest(
        command_id=uuid4(), revision=1, purpose="prepare", selected_text="Task", consent=True
    )


async def reserve(engine: AsyncEngine, owner: UUID, interval: UUID) -> AttemptReservation:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        _, reservation = await FocusAttempts(db).reserve(owner, interval, coach())
        await db.commit()
    assert reservation is not None
    return reservation


async def reserve_as(
    engine: AsyncEngine,
    account: tuple[UUID, UUID],
    boot: UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> AttemptReservation:
    """Reserve through the production code as the worker ``boot`` does."""
    with monkeypatch.context() as patch:
        patch.setattr(attempts, "WORKER_BOOT_ID", boot)
        return await reserve(engine, *account)


async def left_by_a_dead_boot(
    engine: AsyncEngine, account: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> AttemptReservation:
    """A slot reserved while its boot held its lock; the boot then died unjoined."""
    boot = uuid4()
    async with living(database_url_of(engine), boot):
        return await reserve_as(engine, account, boot, monkeypatch)


async def execution(engine: AsyncEngine, identity: UUID) -> FocusExecution:
    async with AsyncSession(engine) as db:
        row = await db.get(FocusExecution, identity)
    assert row is not None
    return row


def recovered() -> float:
    return float(
        lia_orphan_work_recovered_total.labels(work=OrphanWork.FOCUS_COACHING)._value.get()
    )


async def test_a_reservation_is_attested_only_while_its_boot_holds_its_lock(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], owners: list[UUID]
) -> None:
    first = await prepare(async_engine, committed_user_ids, owners)
    second = await prepare(async_engine, committed_user_ids, owners)
    unheld = await reserve(async_engine, *first)
    async with living(database_url_of(async_engine), WORKER_BOOT_ID):
        held = await reserve(async_engine, *second)
    assert not (await execution(async_engine, unheld.id)).liveness_attested
    assert (await execution(async_engine, held.id)).liveness_attested


@pytest.mark.usefixtures("attester")
async def test_a_slot_left_by_a_dead_boot_is_freed_before_the_next_reservation(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = await prepare(async_engine, committed_user_ids, owners)
    dead = await left_by_a_dead_boot(async_engine, account, monkeypatch)
    before = recovered()

    assert await release_dead_producers(account[0]) == 1

    row = await execution(async_engine, dead.id)
    assert (row.phase, row.outcome, row.usage_state) == ("closed", "not_sent", "not_sent")
    assert row.closed_at is not None and row.revoked_at == row.closed_at
    assert row.operator_closed is False  # the server attested it, no operator did
    async with AsyncSession(async_engine) as db:
        payload = await db.get(FocusAttempt, dead.id)
    assert payload is not None and payload.input_encrypted is None
    assert recovered() == before + 1
    await reserve(async_engine, *account)  # the account coaches again


@pytest.mark.usefixtures("attester")
async def test_a_slot_whose_boot_lives_is_never_touched(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = await prepare(async_engine, committed_user_ids, owners)
    boot = uuid4()
    async with living(database_url_of(async_engine), boot):
        alive = await reserve_as(async_engine, account, boot, monkeypatch)
        assert await release_dead_producers(account[0]) == 0
        with pytest.raises(BaseAPIException):
            await reserve(async_engine, *account)
    assert (await execution(async_engine, alive.id)).closed_at is None


@pytest.mark.usefixtures("attester")
async def test_a_slot_nobody_attested_keeps_the_operator_path(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Written before this release, or by a boot without its lock: never taken."""
    account = await prepare(async_engine, committed_user_ids, owners)
    boot = uuid4()
    unattested = await reserve_as(async_engine, account, boot, monkeypatch)

    assert await release_dead_producers(account[0]) == 0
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
    left = await prepare(async_engine, committed_user_ids, owners)
    asker = await prepare(async_engine, committed_user_ids, owners)
    dead = await left_by_a_dead_boot(async_engine, left, monkeypatch)

    monkeypatch.setattr(settings, "focus_producers_max", 2)
    assert await release_dead_producers(asker[0]) == 0  # room left: not in the way
    assert (await execution(async_engine, dead.id)).closed_at is None

    monkeypatch.setattr(settings, "focus_producers_max", 1)
    assert await release_dead_producers(asker[0]) == 1
    assert (await execution(async_engine, dead.id)).closed_at is not None
    await reserve(async_engine, *asker)


@pytest.mark.usefixtures("attester")
async def test_the_former_owner_of_a_freed_slot_dispatches_and_publishes_nothing(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A false « dead » interrupts the coaching; it never lets it spend or publish."""
    account = await prepare(async_engine, committed_user_ids, owners)
    dead = await left_by_a_dead_boot(async_engine, account, monkeypatch)
    assert await release_dead_producers(account[0]) == 1
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException):
            await FocusAttempts(db).claim_dispatch(dead)
        await db.rollback()
        assert not await FocusAttempts(db).publish(
            dead, CoachAnswer(suggestion="late", next_step="late")
        )


@pytest.mark.usefixtures("attester")
async def test_switched_off_nothing_is_freed(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = await prepare(async_engine, committed_user_ids, owners)
    dead = await left_by_a_dead_boot(async_engine, account, monkeypatch)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)
    assert await release_dead_producers(account[0]) == 0
    assert (await execution(async_engine, dead.id)).closed_at is None

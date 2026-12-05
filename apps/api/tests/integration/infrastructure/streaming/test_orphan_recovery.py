"""A graph left by a dead worker is freed by whoever needs its account (ADR-378 amendment 2026-12-04).

On real PostgreSQL and Redis. A worker boot dies here the way PostgreSQL sees a process
die: the session that held its liveness lock ends. ``test_orphan_recovery_process``
kills a real process outright.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import WORKER_LIVENESS_LOCK_SPACE
from src.core.conversation_execution import (
    ExecutionPhase,
    ExecutionRevoked,
    RunAdmission,
    RunBusy,
    RunEnd,
)
from src.core.conversation_target import ConversationRef
from src.core.orphan_work import OrphanWork
from src.domains.conversations.execution_models import ConversationExecution
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.infrastructure.database.worker_liveness import WorkerLiveness, boot_holds_its_lock
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)
from src.infrastructure.streaming import (
    execution_release,
    orphan_recovery,
    run_admission,
    runtime_redis,
)
from tests.fixtures.persisted_runtimes import persist_runtime_targets
from tests.fixtures.worker_liveness import NO_PERIODIC_CHECK, database_url_of, living, sessions_on
from tests.fixtures.worker_liveness import attester as attester

# This process attests other boots' deaths, as every running worker does.
pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("attester")]


@pytest.fixture(autouse=True)
def test_sessions(async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """Connection composition alone; every SQL and Redis transition stays production code."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    for module in (run_admission, runtime_redis, orphan_recovery, execution_release):
        monkeypatch.setattr(module, "get_db_context", session)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)


@pytest.fixture
def database_url(async_engine: AsyncEngine) -> str:
    return database_url_of(async_engine)


async def admit_as(engine: AsyncEngine, target: ConversationRef, boot: UUID) -> RunAdmission:
    """Admit on ``boot``'s behalf through the production repository; the server attests."""
    async with AsyncSession(engine) as db:
        admission = await ConversationExecutionRepository(db).admit(
            target, run_id=str(uuid4()), stream_id=str(uuid4()), worker_id=boot
        )
        await db.commit()
    assert isinstance(admission, RunAdmission)
    return admission


async def orphan(engine: AsyncEngine, database_url: str, target: ConversationRef) -> RunAdmission:
    """An attested graph whose boot then died: its session ended without a close."""
    boot = uuid4()
    async with living(database_url, boot):
        return await admit_as(engine, target, boot)


async def state_of(engine: AsyncEngine, activity_id: UUID) -> tuple[ExecutionPhase, RunEnd | None]:
    async with AsyncSession(engine) as db:
        found = (
            await db.execute(
                select(ConversationExecution.phase, ConversationExecution.end_state).where(
                    ConversationExecution.id == activity_id
                )
            )
        ).one()
    return ExecutionPhase(found.phase), RunEnd(found.end_state) if found.end_state else None


async def attested(engine: AsyncEngine, activity_id: UUID) -> bool:
    async with AsyncSession(engine) as db:
        value = await db.scalar(
            select(ConversationExecution.liveness_attested).where(
                ConversationExecution.id == activity_id
            )
        )
    assert value is not None
    return value


async def reserve(target: ConversationRef) -> RunAdmission | RunBusy:
    return await run_admission.reserve_execution(
        target, run_id=str(uuid4()), stream_id=str(uuid4()), relayed=False
    )


async def release(engine: AsyncEngine, *admissions: RunAdmission) -> None:
    async with AsyncSession(engine) as db:
        for admission in admissions:
            await ConversationExecutionRepository(db).close_owned(admission, end=RunEnd.NORMAL)
        await db.commit()


def recovered() -> float:
    return float(
        lia_orphan_work_recovered_total.labels(work=OrphanWork.CONVERSATION_GRAPH)._value.get()
    )


async def test_an_execution_is_attested_only_while_its_boot_holds_its_lock(
    async_engine: AsyncEngine, database_url: str, committed_user_ids: list[UUID]
) -> None:
    first, second = await persist_runtime_targets(async_engine, committed_user_ids, count=2)
    boot = uuid4()
    unheld = await admit_as(async_engine, first, boot)
    async with living(database_url, boot):
        held = await admit_as(async_engine, second, boot)
    try:
        assert not await attested(async_engine, unheld.activity_id)
        assert await attested(async_engine, held.activity_id)
    finally:
        await release(async_engine, unheld, held)


async def test_an_execution_left_by_a_dead_boot_is_freed_by_the_next_admission(
    async_engine: AsyncEngine, database_url: str, committed_user_ids: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    dead = await orphan(async_engine, database_url, target)
    before = recovered()
    successor = await reserve(target)
    try:
        assert isinstance(successor, RunAdmission)
        assert await state_of(async_engine, dead.activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.INTERRUPTED,
        )
        assert recovered() == before + 1
    finally:
        if isinstance(successor, RunAdmission):
            await release(async_engine, successor)


async def test_an_execution_whose_boot_lives_is_never_touched(
    async_engine: AsyncEngine, database_url: str, committed_user_ids: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    boot = uuid4()
    async with living(database_url, boot):
        occupant = await admit_as(async_engine, target, boot)
        try:
            assert isinstance(await reserve(target), RunBusy)
            assert await state_of(async_engine, occupant.activity_id) == (
                ExecutionPhase.RUNNING,
                None,
            )
        finally:
            await release(async_engine, occupant)


async def test_an_execution_nobody_attested_keeps_the_operator_path(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """Rows written before this release, or by a boot without its lock, are never taken."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    occupant = await admit_as(async_engine, target, uuid4())
    try:
        assert isinstance(await reserve(target), RunBusy)
        assert await state_of(async_engine, occupant.activity_id) == (ExecutionPhase.RUNNING, None)
    finally:
        await release(async_engine, occupant)


async def test_two_admissions_meeting_one_orphan_free_it_once(
    async_engine: AsyncEngine, database_url: str, committed_user_ids: list[UUID]
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    await orphan(async_engine, database_url, target)
    before = recovered()
    results = await asyncio.gather(reserve(target), reserve(target))
    admitted = [result for result in results if isinstance(result, RunAdmission)]
    try:
        assert len(admitted) == 1
        assert sum(isinstance(result, RunBusy) for result in results) == 1
        assert recovered() == before + 1
    finally:
        await release(async_engine, *admitted)


async def test_a_boot_that_takes_its_lock_back_mid_recovery_gets_nothing_back(
    async_engine: AsyncEngine,
    database_url: str,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quarantined in the first transaction, the close never reads the lock again."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    dead = await orphan(async_engine, database_url, target)
    back = WorkerLiveness(dead.worker_id, database_url, check_seconds=NO_PERIODIC_CHECK)
    actual_revoke = execution_release.revoke_runtime_writes

    async def revoke_while_the_boot_returns(admission: RunAdmission) -> None:
        assert await back.check()  # the same boot holds its lock again
        await actual_revoke(admission)

    monkeypatch.setattr(orphan_recovery, "revoke_runtime_writes", revoke_while_the_boot_returns)
    try:
        successor = await reserve(target)
        assert isinstance(successor, RunAdmission)
        assert await state_of(async_engine, dead.activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.INTERRUPTED,
        )
        await release(async_engine, successor)
    finally:
        await back.stop()


async def test_the_former_owner_of_a_freed_execution_can_write_nothing(
    async_engine: AsyncEngine, database_url: str, committed_user_ids: list[UUID]
) -> None:
    """A false « dead » interrupts a turn; it never lets two writers share a runtime."""
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    dead = await orphan(async_engine, database_url, target)
    assert await orphan_recovery.recover_orphaned_execution(target.owner_id)
    async with AsyncSession(async_engine) as db:
        repository = ConversationExecutionRepository(db)
        with pytest.raises(ExecutionRevoked):
            await repository.require_current(dead)
        assert not await repository.touch(dead)


async def test_the_active_run_read_reports_no_occupant_left_by_a_dead_boot(
    async_engine: AsyncEngine, database_url: str, committed_user_ids: list[UUID]
) -> None:
    """Read-only: nothing is freed by reading, and the exact stream stays readable."""
    dead_target, live_target = await persist_runtime_targets(
        async_engine, committed_user_ids, count=2
    )
    dead = await orphan(async_engine, database_url, dead_target)
    boot = uuid4()
    async with living(database_url, boot):
        alive = await admit_as(async_engine, live_target, boot)
        async with AsyncSession(async_engine) as db:
            repository = ConversationExecutionRepository(db)
            assert await repository.snapshot_for_owner(dead_target.owner_id) is None
            assert await repository.snapshot_for_owner(live_target.owner_id) is not None
            exact = await repository.snapshot_for_owner(
                dead_target.owner_id, stream_id=dead.stream_id
            )
            assert exact is not None
        await release(async_engine, alive)
    assert await state_of(async_engine, dead.activity_id) == (ExecutionPhase.RUNNING, None)
    await release(async_engine, dead)


async def test_switched_off_nothing_is_freed_and_the_occupant_is_reported(
    async_engine: AsyncEngine,
    database_url: str,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    dead = await orphan(async_engine, database_url, target)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)
    try:
        assert isinstance(await reserve(target), RunBusy)
        async with AsyncSession(async_engine) as db:
            assert (
                await ConversationExecutionRepository(db).snapshot_for_owner(target.owner_id)
                is not None
            )
        assert await state_of(async_engine, dead.activity_id) == (ExecutionPhase.RUNNING, None)
    finally:
        await release(async_engine, dead)


async def _backend_of(engine: AsyncEngine, boot: UUID) -> int:
    """The server process whose session holds ``boot``'s lock."""
    async with AsyncSession(engine) as db:
        key = await db.scalar(text("SELECT hashtext(:boot)"), {"boot": str(boot)})
        assert key is not None
        pid = await db.scalar(
            text(
                "SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND granted "
                "AND objsubid = 2 AND classid = CAST(:space AS oid) "
                "AND objid = CAST(:key AS oid)"
            ),
            {"space": WORKER_LIVENESS_LOCK_SPACE, "key": key % 2**32},
        )
    assert pid is not None
    return int(pid)


async def test_a_lost_session_is_taken_back_and_its_gap_attests_nothing(
    async_engine: AsyncEngine, database_url: str, committed_user_ids: list[UUID]
) -> None:
    """The worker never stops admitting; what it admits without its lock is not attested."""
    gap_target, back_target = await persist_runtime_targets(
        async_engine, committed_user_ids, count=2
    )
    boot = uuid4()
    async with living(database_url, boot, probe_sessions=sessions_on(async_engine)) as holder:
        pid = await _backend_of(async_engine, boot)
        async with AsyncSession(async_engine) as db:
            await db.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
            await db.commit()
        async with asyncio.timeout(10):
            while True:
                async with AsyncSession(async_engine) as db:
                    if not await boot_holds_its_lock(db, boot):
                        break
                await asyncio.sleep(0.02)
        in_gap = await admit_as(async_engine, gap_target, boot)
        assert holder.held  # nothing told it yet: its belief lags until it asks
        assert await holder.check()  # the server reads the key free: taken back at once
        assert await _backend_of(async_engine, boot) != pid  # on a new session, same boot
        taken_back = await admit_as(async_engine, back_target, boot)
        try:
            assert not await attested(async_engine, in_gap.activity_id)
            assert await attested(async_engine, taken_back.activity_id)
        finally:
            await release(async_engine, in_gap, taken_back)


async def test_an_idle_liveness_session_holds_no_transaction_and_no_snapshot(
    async_engine: AsyncEngine, database_url: str
) -> None:
    boot = uuid4()
    async with living(database_url, boot):
        pid = await _backend_of(async_engine, boot)
        async with AsyncSession(async_engine) as db:
            row = (
                await db.execute(
                    text(
                        "SELECT state, backend_xmin, xact_start FROM pg_stat_activity "
                        "WHERE pid = :pid"
                    ),
                    {"pid": pid},
                )
            ).one()
    assert row.state == "idle"
    assert row.backend_xmin is None
    assert row.xact_start is None


async def _index_builds(engine: AsyncEngine, name: str, *, seconds: float) -> bool:
    """Whether ``CREATE INDEX CONCURRENTLY`` finishes within ``seconds``."""
    async with engine.connect() as raw:
        connection = await raw.execution_options(isolation_level="AUTOCOMMIT")
        try:
            async with asyncio.timeout(seconds):
                await connection.execute(
                    text(f"CREATE INDEX CONCURRENTLY {name} ON liveness_cic_probe (id)")
                )
            return True
        except TimeoutError:
            return False


async def test_an_idle_liveness_session_never_holds_back_an_index_build(
    async_engine: AsyncEngine, database_url: str
) -> None:
    """With its control: an open transaction does hold one back (the measure can fail)."""
    async with async_engine.connect() as raw:
        setup = await raw.execution_options(isolation_level="AUTOCOMMIT")
        await setup.execute(text("DROP TABLE IF EXISTS liveness_cic_probe"))
        await setup.execute(text("CREATE TABLE liveness_cic_probe (id int)"))
        await setup.execute(text("INSERT INTO liveness_cic_probe SELECT generate_series(1, 100)"))
    try:
        async with living(database_url, uuid4()):
            assert await _index_builds(async_engine, "liveness_cic_a", seconds=10)
        async with AsyncSession(async_engine) as snapshot:
            await snapshot.execute(text("SELECT count(*) FROM liveness_cic_probe"))
            assert not await _index_builds(async_engine, "liveness_cic_b", seconds=2)
            await snapshot.rollback()
    finally:
        async with async_engine.connect() as raw:
            teardown = await raw.execution_options(isolation_level="AUTOCOMMIT")
            await teardown.execute(text("DROP TABLE IF EXISTS liveness_cic_probe"))


async def test_concurrent_readings_of_a_dead_boot_both_read_it_gone(
    async_engine: AsyncEngine,
) -> None:
    """Shared, never exclusive: the second reading would otherwise read « alive »."""
    dead = uuid4()
    async with AsyncSession(async_engine) as first, AsyncSession(async_engine) as second:
        assert not await boot_holds_its_lock(first, dead)
        assert not await boot_holds_its_lock(second, dead)
        await first.rollback()
        await second.rollback()

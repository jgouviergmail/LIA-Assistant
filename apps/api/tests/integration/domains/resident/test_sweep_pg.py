"""The sweep that wakes the lived-in accounts, on a real server (spec 2026-12-22, « The wake »).

The claims, « due », the arrivals and what is freed are production code; a session is a
double that says when it starts and waits to be let go, so that what runs beside what is
what these tests decide. What a session does is proven in ``test_session_pg.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from prometheus_client import REGISTRY
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.conversation_selection import ConversationSelection
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.agents.api.resident_reading import arrivals
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import ConversationMessage
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.repository import Claimed, ResidentRepository, SessionReport
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.infrastructure.async_utils import wait_all_background_tasks
from src.infrastructure.database import session as database
from src.infrastructure.observability.metrics import background_job_errors_total
from src.infrastructure.resident.assistant_gateway import Arrivals
from src.infrastructure.scheduler import resident_sweep as module
from src.infrastructure.scheduler.resident_sweep import run_resident_sweep, stop_resident_sessions
from tests.fixtures.worker_liveness import attester as attester
from tests.fixtures.worker_liveness import database_url_of, living
from tests.helpers.committed_users import commit_owner
from tests.helpers.resident_door import door_installed

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _stopped() -> int:
    """Stop the sessions as the shutdown does: asked, then joined with the other tasks.

    Bounded under the join's own timeout, which cancels whatever still runs: a session the
    stop did not cancel fails here instead of being ended by the join.
    """
    count = stop_resident_sessions()
    async with asyncio.timeout(5):
        await wait_all_background_tasks(timeout=10)
    return count


class _Lock:
    """The scheduler's lock, free unless a test says another worker holds it."""

    acquired = True

    def __init__(self, *_: Any, **__: Any) -> None:
        pass

    async def __aenter__(self) -> _Lock:
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None


class _Door:
    """Only what the sweep asks: what arrived, read for real unless a test says it cannot be."""

    def __init__(self, unread: set[UUID]) -> None:
        self._unread = unread

    async def arrivals(self, user_id: UUID, since: datetime, limit: int) -> Arrivals:
        if user_id in self._unread:
            raise RuntimeError("its records do not read")
        return await arrivals(user_id, since, limit)


@dataclass
class _Night:
    """The accounts, the sessions the sweep starts, and the ceilings."""

    engine: AsyncEngine
    identities: list[UUID]
    started: list[Claimed] = field(default_factory=list)
    blocked: set[UUID] = field(default_factory=set)
    unread: set[UUID] = field(default_factory=set)
    asked: list[UUID] = field(default_factory=list)
    let_go: asyncio.Event = field(default_factory=asyncio.Event)
    ended: list[str] = field(default_factory=list)

    async def session(self, claim: Claimed) -> SessionEnd:
        self.started.append(claim)
        ending = SessionEnd.ABANDONED
        try:
            await self.let_go.wait()
            ending = SessionEnd.RESTED
        finally:
            self.ended.append(ending.value)
            async with AsyncSession(self.engine) as db:
                await ResidentRepository(db).release(
                    claim, SessionReport(ending, rest_asked_seconds=600), now=datetime.now(UTC)
                )
                await db.commit()
        return ending

    async def verdict(self, user_id: UUID) -> UsageLimitCheckResult:
        self.asked.append(user_id)
        if user_id in self.blocked:
            return UsageLimitCheckResult(False, UsageLimitStatus.BLOCKED_LIMIT, "limit", "cost")
        return UsageLimitCheckResult(True, UsageLimitStatus.OK, None, None)

    async def account(self, *, wakes_in: float = -60, **fields: Any) -> UUID:
        """A lived-in account whose wake is ``wakes_in`` seconds from now."""
        now = datetime.now(UTC)
        user_id = await commit_owner(self.engine, self.identities)
        async with AsyncSession(self.engine) as db:
            row = await ResidentRepository(db).ensure(user_id, now=now - timedelta(days=1))
            row.enabled = True
            row.next_wake_at = now + timedelta(seconds=wakes_in)
            for name, value in fields.items():
                setattr(row, name, value)
            await db.commit()
        return user_id

    async def row(self, user_id: UUID) -> Resident:
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            row = await ResidentRepository(db).get(user_id)
            assert row is not None
            return row

    async def arrives(self, user_id: UUID, *, ago: timedelta) -> None:
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            main = await ConversationCatalogueService(db).resolve_target(
                user_id, ConversationSelection(), create_primary=True
            )
            assert main is not None
            db.add(
                ConversationMessage(
                    conversation_id=main.id,
                    role="assistant",
                    content="Rappel : arroser",
                    created_at=datetime.now(UTC) - ago,
                )
            )
            await db.commit()

    async def sweeps(self) -> list[UUID]:
        """One tick; the accounts whose session it started."""
        before = len(self.started)
        await run_resident_sweep()
        for _ in range(100):  # the sessions start in tasks of their own
            await asyncio.sleep(0)
        return [claim.user_id for claim in self.started[before:]]

    async def everyone_rests(self) -> None:
        self.let_go.set()
        await asyncio.wait_for(asyncio.gather(*module.running_sessions()), timeout=10)
        self.let_go.clear()


@pytest_asyncio.fixture
async def night(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[_Night]:
    monkeypatch.setattr(
        database, "AsyncSessionLocal", async_sessionmaker(async_engine, expire_on_commit=False)
    )
    monkeypatch.setattr(settings, "resident_enabled", True)
    monkeypatch.setattr(module, "_stopping", False)
    monkeypatch.setattr(settings, "resident_max_concurrent_sessions", 2)
    monkeypatch.setattr(settings, "resident_min_rest_seconds", 300)
    monkeypatch.setattr(settings, "resident_max_rest_seconds", 7200)

    async def redis() -> object:
        return object()

    around = _Night(async_engine, committed_user_ids)
    monkeypatch.setattr(module, "SchedulerLock", _Lock)
    monkeypatch.setattr(module, "get_redis_cache", redis)
    monkeypatch.setattr(module, "run_session", around.session)
    monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(around.verdict))
    try:
        with door_installed(_Door(around.unread)):
            yield around
    finally:
        _Lock.acquired = True
        await _stopped()


class TestWhoIsWoken:
    async def test_a_due_account_lives_a_session_and_the_tick_does_not_wait_for_it(
        self, night: _Night
    ) -> None:
        due = await night.account()
        await night.account(wakes_in=3600)

        assert await night.sweeps() == [due]

        # Still in session: the tick has ended, and the next one leaves it alone.
        row = await night.row(due)
        assert (row.worker_boot_id, night.ended) == (WORKER_BOOT_ID, [])
        assert await night.sweeps() == []
        await night.everyone_rests()
        assert (await night.row(due)).last_ending is SessionEnd.RESTED

    async def test_how_late_a_wake_was_is_measured_from_when_it_was_due(
        self, night: _Night
    ) -> None:
        name = "resident_wake_latency_seconds"
        before = [REGISTRY.get_sample_value(f"{name}_{one}") or 0.0 for one in ("count", "sum")]
        await night.account(wakes_in=-300)

        await night.sweeps()

        count, late = [
            REGISTRY.get_sample_value(f"{name}_{one}") or 0.0 for one in ("count", "sum")
        ]
        assert count == before[0] + 1
        assert 300 <= late - before[1] < 360

    async def test_no_more_sessions_run_at_once_than_the_setting_says(self, night: _Night) -> None:
        third = await night.account(wakes_in=-10)
        first, second = await night.account(wakes_in=-300), await night.account(wakes_in=-200)

        assert await night.sweeps() == [first, second]
        assert await night.sweeps() == []
        # No verdict is asked for whoever could not be given a place.
        assert night.asked == [first, second]

        await night.everyone_rests()
        assert await night.sweeps() == [third]

    async def test_a_blocked_account_is_skipped_stays_due_and_holds_nobody_back(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Review Focus 5: a ceiling reached, no session, no model call, no failure."""
        monkeypatch.setattr(settings, "resident_max_concurrent_sessions", 1)
        blocked, allowed = await night.account(wakes_in=-300), await night.account(wakes_in=-10)
        night.blocked.add(blocked)
        skipped = {"reason": "blocked_limit"}
        before = REGISTRY.get_sample_value("resident_sessions_skipped_total", skipped) or 0.0

        assert await night.sweeps() == [allowed]

        # Which ceiling: the account's own, or the instance's day.
        assert REGISTRY.get_sample_value("resident_sessions_skipped_total", skipped) == before + 1

        row = await night.row(blocked)
        assert (row.claim_token, row.last_ending, row.failures_in_a_row) == (None, None, 0)
        async with AsyncSession(night.engine) as db:
            opened = await db.scalar(
                select(func.count())
                .select_from(ResidentSession)
                .where(ResidentSession.user_id == blocked)
            )
        assert opened == 0
        # Once the ceiling lifts, the very next tick wakes it.
        await night.everyone_rests()
        night.blocked.clear()
        assert await night.sweeps() == [blocked]

    async def test_a_closed_capability_starts_nothing_and_keeps_the_rows(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        due = await night.account()

        async def closed(_: object) -> bool:
            return False

        monkeypatch.setattr(module, "is_capability_enabled", closed)

        assert await night.sweeps() == []

        assert (await night.row(due)).enabled is True and night.asked == []

    async def test_a_tick_another_worker_holds_does_nothing(self, night: _Night) -> None:
        await night.account()
        _Lock.acquired = False

        assert await night.sweeps() == []

    async def test_a_tick_that_breaks_is_counted_and_told_to_the_scheduler(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await night.account()

        async def unreachable(*_: object) -> int:
            raise RuntimeError("the database went away")

        monkeypatch.setattr(module, "free_dead_sessions", unreachable)
        failed = background_job_errors_total.labels(job_name="resident_sweep")
        before = failed._value.get()

        with pytest.raises(RuntimeError, match="the database went away"):
            await run_resident_sweep()

        assert failed._value.get() == before + 1


class TestSomethingArrived:
    async def test_an_arrival_wakes_a_resting_account_once_the_minimal_rest_is_over(
        self, night: _Night
    ) -> None:
        now = datetime.now(UTC)
        rested, just_ended = [
            await night.account(
                wakes_in=3600,
                last_ending=SessionEnd.RESTED,
                last_ended_at=now - timedelta(seconds=ago),
                last_read_at=now - timedelta(seconds=ago),
            )
            for ago in (301, 60)
        ]
        for user_id in (rested, just_ended):
            await night.arrives(user_id, ago=timedelta(seconds=30))

        assert await night.sweeps() == [rested]

        (claim,) = night.started
        assert claim.trigger is WakeTrigger.ARRIVAL
        # The other one keeps its minimal rest: it wakes when it is over, for that reason.
        other = await night.row(just_ended)
        assert other.next_wake_at == other.last_ended_at + timedelta(seconds=300)  # type: ignore[operator]
        assert other.wake_trigger is WakeTrigger.ARRIVAL

    async def test_what_a_failing_account_never_read_does_not_wake_it_again(
        self, night: _Night
    ) -> None:
        """Its rest doubles at each failure: an unread message is no way round it."""
        now = datetime.now(UTC)
        failing = await night.account(
            wakes_in=1200,
            last_ending=SessionEnd.FAILED,
            last_ended_at=now - timedelta(seconds=1200),
            last_read_at=now - timedelta(days=1),
            failures_in_a_row=3,
        )
        await night.arrives(failing, ago=timedelta(hours=1))

        assert await night.sweeps() == []
        assert (await night.row(failing)).wake_trigger is None

    async def test_nothing_new_wakes_nobody_early(self, night: _Night) -> None:
        now = datetime.now(UTC)
        user_id = await night.account(
            wakes_in=3600,
            last_ending=SessionEnd.RESTED,
            last_ended_at=now - timedelta(hours=1),
            last_read_at=now,
        )
        await night.arrives(user_id, ago=timedelta(minutes=5))  # read already

        assert await night.sweeps() == []
        assert (await night.row(user_id)).wake_trigger is None

    async def test_an_account_whose_arrivals_cannot_be_read_holds_nobody_back(
        self, night: _Night
    ) -> None:
        """One account's records that do not read: the others wake, and whoever is due."""
        now = datetime.now(UTC)
        resting = {
            "last_ended_at": now - timedelta(hours=1),
            "last_read_at": now - timedelta(hours=1),
        }
        unread = await night.account(wakes_in=1800, last_ending=SessionEnd.RESTED, **resting)
        waiting = await night.account(wakes_in=3600, last_ending=SessionEnd.RESTED, **resting)
        for user_id in (unread, waiting):
            await night.arrives(user_id, ago=timedelta(seconds=30))
        night.unread.add(unread)
        failed = background_job_errors_total.labels(job_name="resident_sweep")
        before = failed._value.get()

        assert await night.sweeps() == [waiting]

        # Said where every defect of a job is: the tick went on, and did not hide it.
        assert failed._value.get() == before + 1
        assert (await night.row(unread)).wake_trigger is None

    async def test_a_paused_account_is_not_even_looked_at(self, night: _Night) -> None:
        now = datetime.now(UTC)
        user_id = await night.account(wakes_in=3600, paused_at=now, last_read_at=now)
        await night.arrives(user_id, ago=timedelta(0))

        assert await night.sweeps() == []
        assert (await night.row(user_id)).wake_trigger is None


class TestWhatIsLeftBehind:
    async def test_a_session_a_dead_worker_left_is_freed_by_the_next_tick(
        self, night: _Night, attester: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
        user_id, dead = await night.account(), uuid4()
        async with living(database_url_of(night.engine), dead):
            async with AsyncSession(night.engine) as db:
                await ResidentRepository(db).claim_due(datetime.now(UTC), dead, 1)
                await db.commit()

        assert await night.sweeps() == []

        row = await night.row(user_id)
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.ABANDONED)

    async def test_a_session_of_this_worker_that_no_task_runs_is_freed(self, night: _Night) -> None:
        """Its release could not be written (the database was gone): this worker knows what it runs."""
        user_id = await night.account()
        async with AsyncSession(night.engine) as db:
            (claim,) = await ResidentRepository(db).claim_due(datetime.now(UTC), WORKER_BOOT_ID, 1)
            await db.commit()

        assert await night.sweeps() == []

        row = await night.row(user_id)
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.ABANDONED)
        assert claim.claim_token is not None

    async def test_a_session_of_this_worker_that_runs_is_left_alone(self, night: _Night) -> None:
        user_id = await night.account()
        await night.sweeps()

        await night.sweeps()

        assert (await night.row(user_id)).claim_token == night.started[0].claim_token

    async def test_another_workers_session_is_not_judged_from_here(self, night: _Night) -> None:
        """Whether that worker lives is the server's to say, never this one's."""
        user_id = await night.account()
        async with AsyncSession(night.engine) as db:
            (claim,) = await ResidentRepository(db).claim_due(datetime.now(UTC), uuid4(), 1)
            await db.commit()

        await night.sweeps()

        assert (await night.row(user_id)).claim_token == claim.claim_token


class TestSessionsFailingInARow:
    """Read from the rows at each tick: a rest doubles at each failure, up to a week, so a
    window of ends would empty while the account still fails."""

    @staticmethod
    def _told() -> float | None:
        told: float | None = REGISTRY.get_sample_value("resident_failures_in_a_row")
        return told

    async def test_the_worst_of_the_accounts_that_may_run_is_told(self, night: _Night) -> None:
        await night.account(wakes_in=3600, failures_in_a_row=2)
        await night.account(wakes_in=86_400, failures_in_a_row=4)
        await night.account(failures_in_a_row=9, paused_at=datetime.now(UTC))
        await night.account(failures_in_a_row=8, enabled=False)

        await night.sweeps()

        assert self._told() == 4

    async def test_a_session_carried_through_ends_it(self, night: _Night) -> None:
        await night.account(failures_in_a_row=3)
        await night.sweeps()
        assert self._told() == 3

        await night.everyone_rests()
        await night.sweeps()

        assert self._told() == 0

    async def test_nobody_fails_once_nobody_may_run(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await night.account(wakes_in=3600, failures_in_a_row=5)
        await night.sweeps()
        assert self._told() == 5

        monkeypatch.setattr(settings, "resident_enabled", False)
        await night.sweeps()

        assert self._told() == 0


class TestTheStop:
    async def test_the_shutdown_stops_every_session_and_joins_their_close(
        self, night: _Night
    ) -> None:
        """Review Focus 4: the worker stops mid-session."""
        users = [await night.account(), await night.account()]
        await night.sweeps()

        assert await _stopped() == 2

        assert night.ended == ["abandoned", "abandoned"]
        assert [(await night.row(user_id)).claim_token for user_id in users] == [None, None]
        assert module.running_sessions() == []

    async def test_a_stop_with_nothing_running_is_nothing(self, night: _Night) -> None:
        assert await _stopped() == 0

        assert night.ended == []

    async def test_a_tick_still_running_at_the_stop_claims_nothing(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The scheduler lets a running tick go on: what it then started, nobody would stop."""
        user_id = await night.account()
        verdict = UsageLimitService.check_user_allowed

        async def meanwhile(one: UUID) -> UsageLimitCheckResult:
            stop_resident_sessions()
            return await verdict(one)

        monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(meanwhile))

        assert await night.sweeps() == []
        assert (await night.row(user_id)).claim_token is None

    async def test_a_session_claimed_while_the_worker_stops_is_given_back_at_once(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Nobody would run it: its account does not wait for this worker to be read dead."""
        user_id = await night.account()
        claims = ResidentRepository.claim_due

        async def meanwhile(*given: Any, **named: Any) -> list[Claimed]:
            claimed = await claims(*given, **named)
            stop_resident_sessions()
            return claimed

        monkeypatch.setattr(ResidentRepository, "claim_due", meanwhile)

        assert await night.sweeps() == []
        row = await night.row(user_id)
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.ABANDONED)
        assert row.failures_in_a_row == 0

    async def test_a_session_that_broke_is_not_kept_as_running(
        self, night: _Night, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def breaks(_: Claimed) -> SessionEnd:
            raise RuntimeError("a defect of the session")

        monkeypatch.setattr(module, "run_session", breaks)
        user_id = await night.account()

        await night.sweeps()

        assert module.running_sessions() == []
        # Its claim is this worker's and no task runs it: the next tick frees it.
        async with AsyncSession(night.engine) as db:
            await db.execute(
                update(Resident).where(Resident.user_id == user_id).values(next_wake_at=None)
            )
            await db.commit()
        await night.sweeps()
        assert (await night.row(user_id)).claim_token is None

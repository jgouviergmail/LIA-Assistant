"""A session's claim, on real PostgreSQL (spec 2026-12-22, « The wake »; ADR-378).

One worker claims a due account, with its session's row opened in the same transaction;
only the claim's owner releases it, and the release writes how the session ended, how many
failed in a row and when the account wakes next. A claim a dead worker left is freed on
the SERVER's word alone — never on its age — and only if the server attested that worker
alive when it claimed.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.orphan_work import OrphanWork
from src.core.security.utils import decrypt_data
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.resident import repository as module
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.repository import (
    Claimed,
    ResidentRepository,
    SessionReport,
    free_dead_sessions,
    free_lost_sessions,
)
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.users.models import User
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)
from tests.fixtures.worker_liveness import attester as attester
from tests.fixtures.worker_liveness import database_url_of, living
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_NOW = datetime(2027, 3, 27, 23, 0, tzinfo=UTC)
_BOOT_A, _BOOT_B = uuid.uuid4(), uuid.uuid4()


@pytest.fixture(autouse=True)
def bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "resident_min_rest_seconds", 900)
    monkeypatch.setattr(settings, "resident_max_rest_seconds", 7200)


async def _account(db: AsyncSession, **fields: Any) -> uuid.UUID:
    values: dict[str, Any] = {
        "email": f"resident_claims_{uuid.uuid4().hex[:8]}@example.com",
        "hashed_password": "x",
        "is_active": True,
        "is_verified": True,
        "is_superuser": False,
        "full_name": "An account",
    }
    user = User(**{**values, **fields})
    db.add(user)
    await db.flush()
    return user.id


async def _due(
    db: AsyncSession, user_id: uuid.UUID | None = None, *, minutes_late: int = 1, **fields: Any
) -> uuid.UUID:
    """A lived-in account whose wake is past, unless ``fields`` say otherwise."""
    user_id = user_id or await _account(db)
    row = await ResidentRepository(db).ensure(user_id, now=_NOW - timedelta(days=1))
    row.enabled = True
    row.next_wake_at = _NOW - timedelta(minutes=minutes_late)
    for name, value in fields.items():
        setattr(row, name, value)
    await db.flush()
    return user_id


async def _row(db: AsyncSession, user_id: uuid.UUID) -> Resident:
    row = await ResidentRepository(db).get(user_id, for_update=True)
    assert row is not None
    return row


async def _sessions(db: AsyncSession, user_id: uuid.UUID) -> list[ResidentSession]:
    rows = await db.scalars(
        select(ResidentSession)
        .where(ResidentSession.user_id == user_id)
        .order_by(ResidentSession.started_at, ResidentSession.id)
        .execution_options(populate_existing=True)
    )
    return list(rows.all())


class TestClaiming:
    async def test_a_due_account_is_claimed_with_its_session_opened(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _due(async_session, wake_trigger=WakeTrigger.MANUAL)

        (claim,) = await ResidentRepository(async_session).claim_due(_NOW, _BOOT_A, 5)

        row = await _row(async_session, user_id)
        assert (row.claim_token, row.claimed_at, row.worker_boot_id) == (
            claim.claim_token,
            _NOW,
            _BOOT_A,
        )
        # Nothing holds that boot's lock here: the claim says so, and nobody may free it.
        assert row.liveness_attested is False
        # Why it wakes is told to the session, once.
        assert (claim.user_id, claim.trigger, row.wake_trigger) == (
            user_id,
            WakeTrigger.MANUAL,
            None,
        )
        (session,) = await _sessions(async_session, user_id)
        assert (session.id, session.trigger, session.started_at) == (
            claim.session_id,
            WakeTrigger.MANUAL,
            _NOW,
        )
        assert (session.ended_at, session.ending, session.run_id) == (None, None, claim.run_id)
        assert claim.run_id.endswith(claim.session_id.hex) and len(claim.run_id) <= 100
        # When it was due: how late the wake is, whoever measures it.
        assert claim.due_at == _NOW - timedelta(minutes=1)

    async def test_a_wake_nobody_brought_forward_is_the_clocks(
        self, async_session: AsyncSession
    ) -> None:
        await _due(async_session)

        (claim,) = await ResidentRepository(async_session).claim_due(_NOW, _BOOT_A, 5)

        assert claim.trigger is WakeTrigger.CLOCK

    async def test_only_what_is_due_is_claimed(self, async_session: AsyncSession) -> None:
        due = await _due(async_session)
        await _due(async_session, enabled=False)
        await _due(async_session, paused_at=_NOW - timedelta(hours=1))
        await _due(async_session, next_wake_at=_NOW + timedelta(seconds=1))
        await _due(async_session, next_wake_at=None)
        await _due(async_session, await _account(async_session, is_superuser=True))
        await _due(async_session, await _account(async_session, is_active=False))
        at_the_instant = await _due(async_session, next_wake_at=_NOW)

        claimed = await ResidentRepository(async_session).claim_due(_NOW, _BOOT_A, 50)

        assert {claim.user_id for claim in claimed} == {due, at_the_instant}

    async def test_an_account_in_session_is_not_claimed_again(
        self, async_session: AsyncSession
    ) -> None:
        await _due(async_session)
        repository = ResidentRepository(async_session)
        await repository.claim_due(_NOW, _BOOT_A, 5)

        assert await repository.claim_due(_NOW + timedelta(hours=1), _BOOT_B, 5) == []

    async def test_the_longest_overdue_are_claimed_first_up_to_the_limit(
        self, async_session: AsyncSession
    ) -> None:
        late = await _due(async_session, minutes_late=5)
        later = await _due(async_session, minutes_late=30)
        await _due(async_session, minutes_late=1)
        repository = ResidentRepository(async_session)

        claimed = await repository.claim_due(_NOW, _BOOT_A, 2)

        assert [claim.user_id for claim in claimed] == [later, late]
        assert await repository.claim_due(_NOW, _BOOT_A, 0) == []
        assert await repository.claim_due(_NOW, _BOOT_A, -1) == []

    async def test_only_the_accounts_named_are_claimed_when_some_are(
        self, async_session: AsyncSession
    ) -> None:
        """A sweep leaves out the ones a ceiling blocks: they stay due."""
        blocked = await _due(async_session, minutes_late=30)
        allowed = await _due(async_session, minutes_late=5)
        resting = await _due(async_session, next_wake_at=_NOW + timedelta(hours=1))
        repository = ResidentRepository(async_session)

        claimed = await repository.claim_due(_NOW, _BOOT_A, 5, among=[allowed, resting])

        # Named or not, an account that is not due is not claimed.
        assert [claim.user_id for claim in claimed] == [allowed]
        assert (await _row(async_session, blocked)).claim_token is None
        assert await repository.claim_due(_NOW, _BOOT_A, 5, among=[]) == []

    async def test_a_session_row_left_open_is_closed_before_a_new_one_opens(
        self, async_session: AsyncSession
    ) -> None:
        """An operator freed a claim by hand: the journal's open row must not wedge the account."""
        user_id = await _due(async_session)
        left = ResidentSession(
            user_id=user_id,
            trigger=WakeTrigger.CLOCK,
            started_at=_NOW - timedelta(days=2),
            run_id="resident_session_left",
        )
        async_session.add(left)
        await async_session.flush()

        (claim,) = await ResidentRepository(async_session).claim_due(_NOW, _BOOT_A, 5)

        old, new = await _sessions(async_session, user_id)
        assert (old.id, old.ending, old.ended_at) == (left.id, SessionEnd.ABANDONED, _NOW)
        assert (new.id, new.ended_at) == (claim.session_id, None)

    async def test_two_sweeps_claim_a_due_account_once(
        self, async_engine: AsyncEngine, committed_user_ids: list[uuid.UUID]
    ) -> None:
        user_id = await commit_owner(async_engine, committed_user_ids)
        async with AsyncSession(async_engine, expire_on_commit=False) as setup:
            await _due(setup, user_id)
            await setup.commit()

        async with (
            AsyncSession(async_engine, expire_on_commit=False) as first,
            AsyncSession(async_engine, expire_on_commit=False) as second,
        ):
            mine = await ResidentRepository(first).claim_due(_NOW, _BOOT_A, 5)
            # The first has not committed: the row is locked, and skipped, never waited for.
            theirs = await asyncio.wait_for(
                ResidentRepository(second).claim_due(_NOW, _BOOT_B, 5), timeout=10
            )
            await first.commit()
            await second.commit()
            # And once it has, the account is in session.
            after = await ResidentRepository(second).claim_due(_NOW, _BOOT_B, 5)
            await second.commit()

        assert ([claim.user_id for claim in mine], theirs, after) == ([user_id], [], [])


class TestReleasing:
    async def _claimed(self, db: AsyncSession, **fields: Any) -> Claimed:
        await _due(db, **fields)
        (claim,) = await ResidentRepository(db).claim_due(_NOW, _BOOT_A, 5)
        return claim

    async def test_a_rest_ends_the_session_and_sets_the_wake_it_asked_for(
        self, async_session: AsyncSession
    ) -> None:
        claim = await self._claimed(async_session, failures_in_a_row=3)
        ended = _NOW + timedelta(minutes=4)
        report = SessionReport(
            SessionEnd.RESTED,
            steps=7,
            turns=3,
            cards=1,
            rest_asked_seconds=1800,
            rest_line="voir si le rappel a sonné",
        )

        released = await ResidentRepository(async_session).release(claim, report, now=ended)

        row = await _row(async_session, claim.user_id)
        assert released is True
        assert (row.claim_token, row.claimed_at, row.worker_boot_id) == (None, None, None)
        assert row.liveness_attested is False
        assert (row.last_ending, row.last_ended_at) == (SessionEnd.RESTED, ended)
        # It rested: what failed before is forgotten, and it wakes when it asked.
        assert (row.failures_in_a_row, row.rest_asked_seconds) == (0, 1800)
        assert row.next_wake_at == ended + timedelta(seconds=1800)
        assert row.rest_line_encrypted is not None
        assert "rappel" not in row.rest_line_encrypted
        assert decrypt_data(row.rest_line_encrypted) == "voir si le rappel a sonné"
        (session,) = await _sessions(async_session, claim.user_id)
        assert (session.ended_at, session.ending) == (ended, SessionEnd.RESTED)
        assert (session.steps, session.turns, session.cards) == (7, 3, 1)

    @pytest.mark.parametrize(("asked", "waited"), [(5, 900), (999_999, 7200)])
    async def test_a_rest_outside_its_bounds_is_held_to_them(
        self, async_session: AsyncSession, asked: int, waited: int
    ) -> None:
        claim = await self._claimed(async_session)
        report = SessionReport(SessionEnd.RESTED, rest_asked_seconds=asked)

        await ResidentRepository(async_session).release(claim, report, now=_NOW)

        row = await _row(async_session, claim.user_id)
        assert row.next_wake_at == _NOW + timedelta(seconds=waited)
        assert row.rest_asked_seconds == asked

    @pytest.mark.parametrize(("asked", "stored"), [(-30, 0), (10**15, 2**31 - 1)])
    async def test_a_rest_no_column_could_hold_never_keeps_the_account_claimed(
        self, async_session: AsyncSession, asked: int, stored: int
    ) -> None:
        claim = await self._claimed(async_session)
        report = SessionReport(SessionEnd.RESTED, rest_asked_seconds=asked)

        assert await ResidentRepository(async_session).release(claim, report, now=_NOW) is True

        row = await _row(async_session, claim.user_id)
        assert (row.claim_token, row.rest_asked_seconds) == (None, stored)

    async def test_sessions_failed_in_a_row_lengthen_the_rest_up_to_the_maximum(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await _due(async_session)
        repository = ResidentRepository(async_session)
        waits: list[timedelta] = []
        now = _NOW
        for _ in range(5):
            (claim,) = await repository.claim_due(now, _BOOT_A, 5)
            await repository.release(claim, SessionReport(SessionEnd.FAILED), now=now)
            row = await _row(async_session, user_id)
            assert row.next_wake_at is not None
            waits.append(row.next_wake_at - now)
            now = row.next_wake_at

        assert [int(wait.total_seconds()) for wait in waits] == [1800, 3600, 7200, 7200, 7200]
        assert (await _row(async_session, user_id)).failures_in_a_row == 5

    async def test_a_step_cap_wakes_after_the_minimal_rest_and_clears_the_failures(
        self, async_session: AsyncSession
    ) -> None:
        claim = await self._claimed(async_session, failures_in_a_row=2)

        await ResidentRepository(async_session).release(
            claim, SessionReport(SessionEnd.STEP_CAP, steps=12), now=_NOW
        )

        row = await _row(async_session, claim.user_id)
        assert (row.failures_in_a_row, row.next_wake_at) == (0, _NOW + timedelta(seconds=900))

    async def test_what_a_rest_left_does_not_outlive_the_next_session(
        self, async_session: AsyncSession
    ) -> None:
        """Its line was for ONE wake: a session that ends without a rest leaves none."""
        repository = ResidentRepository(async_session)
        claim = await self._claimed(async_session)
        rested = SessionReport(SessionEnd.RESTED, rest_asked_seconds=900, rest_line="suite")
        await repository.release(claim, rested, now=_NOW)
        (again,) = await repository.claim_due(_NOW + timedelta(hours=1), _BOOT_A, 5)

        await repository.release(
            again, SessionReport(SessionEnd.QUOTA_BLOCKED), now=_NOW + timedelta(hours=1)
        )

        row = await _row(async_session, claim.user_id)
        assert (row.rest_asked_seconds, row.rest_line_encrypted) == (None, None)
        assert row.last_ending is SessionEnd.QUOTA_BLOCKED

    async def test_a_rest_only_counts_when_the_session_rested(
        self, async_session: AsyncSession
    ) -> None:
        claim = await self._claimed(async_session)
        report = SessionReport(SessionEnd.FAILED, rest_asked_seconds=7000, rest_line="jamais")

        await ResidentRepository(async_session).release(claim, report, now=_NOW)

        row = await _row(async_session, claim.user_id)
        assert (row.rest_asked_seconds, row.rest_line_encrypted) == (None, None)
        assert row.next_wake_at == _NOW + timedelta(seconds=1800)

    async def test_a_stale_owner_cannot_release_a_claim_taken_over(
        self, async_session: AsyncSession
    ) -> None:
        repository = ResidentRepository(async_session)
        old = await self._claimed(async_session)
        # The first claim is ended from outside, and another worker claims the account.
        row = await _row(async_session, old.user_id)
        row.claim_token = row.claimed_at = row.worker_boot_id = None
        row.next_wake_at = _NOW
        await async_session.flush()
        (new,) = await repository.claim_due(_NOW + timedelta(minutes=1), _BOOT_B, 5)

        released = await repository.release(
            old, SessionReport(SessionEnd.RESTED, rest_asked_seconds=900), now=_NOW
        )

        row = await _row(async_session, old.user_id)
        assert released is False
        assert (row.claim_token, row.worker_boot_id, row.last_ending) == (
            new.claim_token,
            _BOOT_B,
            None,
        )
        sessions = {one.id: one for one in await _sessions(async_session, old.user_id)}
        assert sessions[new.session_id].ended_at is None

    async def test_a_claim_is_released_once(self, async_session: AsyncSession) -> None:
        repository = ResidentRepository(async_session)
        claim = await self._claimed(async_session)
        await repository.release(claim, SessionReport(SessionEnd.RESTED), now=_NOW)

        again = await repository.release(
            claim, SessionReport(SessionEnd.FAILED), now=_NOW + timedelta(hours=1)
        )

        row = await _row(async_session, claim.user_id)
        assert (again, row.last_ending, row.failures_in_a_row) == (False, SessionEnd.RESTED, 0)

    async def test_a_session_may_go_on_only_while_it_holds_its_claim(
        self, async_session: AsyncSession
    ) -> None:
        repository = ResidentRepository(async_session)
        claim = await self._claimed(async_session)

        assert await repository.may_go_on(claim) is True
        await repository.release(claim, SessionReport(SessionEnd.RESTED), now=_NOW)
        assert await repository.may_go_on(claim) is False

    @pytest.mark.parametrize(
        "change", [{"paused_at": _NOW}, {"enabled": False}], ids=["paused", "switched off"]
    )
    async def test_a_session_may_not_go_on_once_its_account_is_stopped(
        self, async_session: AsyncSession, change: dict[str, Any]
    ) -> None:
        repository = ResidentRepository(async_session)
        claim = await self._claimed(async_session)
        row = await _row(async_session, claim.user_id)
        for name, value in change.items():
            setattr(row, name, value)
        await async_session.flush()

        assert await repository.may_go_on(claim) is False

    async def test_a_session_may_not_go_on_in_an_administrators_account(
        self, async_session: AsyncSession
    ) -> None:
        repository = ResidentRepository(async_session)
        claim = await self._claimed(async_session)
        account = await async_session.get(User, claim.user_id)
        assert account is not None
        account.is_superuser = True
        await async_session.flush()

        assert await repository.may_go_on(claim) is False


class TestAWakeBroughtForward:
    """Something wakes an account sooner than it asked: one conditional statement."""

    async def _resting(
        self, db: AsyncSession, *, ended: timedelta | None, **fields: Any
    ) -> uuid.UUID:
        values: dict[str, Any] = {"next_wake_at": _NOW + timedelta(hours=1)}
        if ended is not None:
            values |= {"last_ending": SessionEnd.RESTED, "last_ended_at": _NOW - ended}
        return await _due(db, **{**values, **fields})

    async def test_a_mail_brings_a_later_wake_to_now(self, async_session: AsyncSession) -> None:
        user_id = await self._resting(async_session, ended=timedelta(hours=1))

        brought = await ResidentRepository(async_session).bring_wake_forward(
            user_id, _NOW, WakeTrigger.MAIL
        )

        row = await _row(async_session, user_id)
        assert (brought, row.next_wake_at, row.wake_trigger) == (True, _NOW, WakeTrigger.MAIL)

    async def test_never_sooner_than_the_minimal_rest_after_the_last_session(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await self._resting(async_session, ended=timedelta(seconds=60))
        repository = ResidentRepository(async_session)

        assert await repository.bring_wake_forward(user_id, _NOW, WakeTrigger.ARRIVAL) is True

        row = await _row(async_session, user_id)
        assert row.next_wake_at == _NOW + timedelta(seconds=840)
        # Said again a moment later, it moves nothing: the wake is already the soonest one.
        later = _NOW + timedelta(seconds=30)
        assert await repository.bring_wake_forward(user_id, later, WakeTrigger.MAIL) is False
        assert (await _row(async_session, user_id)).wake_trigger is WakeTrigger.ARRIVAL

    async def test_an_account_that_never_lived_a_session_is_brought_to_now(
        self, async_session: AsyncSession
    ) -> None:
        user_id = await self._resting(async_session, ended=None)

        await ResidentRepository(async_session).bring_wake_forward(user_id, _NOW, WakeTrigger.MAIL)

        assert (await _row(async_session, user_id)).next_wake_at == _NOW

    async def test_nothing_shortens_the_rest_its_failures_lengthened(
        self, async_session: AsyncSession
    ) -> None:
        """A first call that failed read nothing: what waits would wake it at every tick."""
        repository = ResidentRepository(async_session)
        user_id = await _due(async_session)
        (claim,) = await repository.claim_due(_NOW, _BOOT_A, 5)
        await repository.release(claim, SessionReport(SessionEnd.FAILED), now=_NOW)
        later = _NOW + timedelta(seconds=901)  # its minimal rest is over

        brought = await repository.bring_wake_forward(user_id, later, WakeTrigger.ARRIVAL)

        row = await _row(async_session, user_id)
        lengthened = _NOW + timedelta(seconds=1800)
        assert (brought, row.next_wake_at, row.wake_trigger) == (False, lengthened, None)
        # Nobody even asks what arrived for it: no count, no listing of its mailbox.
        assert await repository.resting(later) == []
        assert await repository.rests_since(user_id, later) is None

    async def test_a_wake_already_due_is_never_put_back(self, async_session: AsyncSession) -> None:
        user_id = await self._resting(
            async_session, ended=timedelta(hours=1), next_wake_at=_NOW - timedelta(minutes=5)
        )

        brought = await ResidentRepository(async_session).bring_wake_forward(
            user_id, _NOW, WakeTrigger.MAIL
        )

        row = await _row(async_session, user_id)
        assert (brought, row.next_wake_at) == (False, _NOW - timedelta(minutes=5))
        assert row.wake_trigger is None

    @pytest.mark.parametrize(
        "fields",
        [{"paused_at": _NOW}, {"enabled": False}, {"next_wake_at": None}],
        ids=["paused", "switched off", "no wake to bring"],
    )
    async def test_an_account_that_may_not_run_is_left_alone(
        self, async_session: AsyncSession, fields: dict[str, Any]
    ) -> None:
        user_id = await self._resting(async_session, ended=timedelta(hours=1), **fields)
        before = (await _row(async_session, user_id)).next_wake_at

        brought = await ResidentRepository(async_session).bring_wake_forward(
            user_id, _NOW, WakeTrigger.MAIL
        )

        row = await _row(async_session, user_id)
        assert (brought, row.next_wake_at, row.wake_trigger) == (False, before, None)

    async def test_an_account_in_session_or_never_lived_in_is_left_alone(
        self, async_session: AsyncSession
    ) -> None:
        repository = ResidentRepository(async_session)
        in_session = await _due(async_session)
        await repository.claim_due(_NOW, _BOOT_A, 5)
        ordinary = await _account(async_session)

        for user_id in (in_session, ordinary):
            assert await repository.bring_wake_forward(user_id, _NOW, WakeTrigger.MAIL) is False

    async def test_what_may_wake_it_is_counted_from_the_start_of_its_last_session(
        self, async_session: AsyncSession
    ) -> None:
        """A mail that arrives mid-session, after it read its mailbox, still wakes it."""
        repository = ResidentRepository(async_session)
        user_id = await _due(async_session)
        (claim,) = await repository.claim_due(_NOW, _BOOT_A, 5)
        # In session, nothing may wake it: it is awake.
        assert await repository.rests_since(user_id, _NOW) is None
        ended = _NOW + timedelta(minutes=4)
        await repository.release(
            claim, SessionReport(SessionEnd.RESTED, rest_asked_seconds=7200), now=ended
        )

        later = ended + timedelta(minutes=30)
        assert await repository.rests_since(user_id, later) == _NOW
        # Its wake is as soon as it may be already: there is nothing left to ask.
        await repository.bring_wake_forward(user_id, later, WakeTrigger.MAIL)
        assert await repository.rests_since(user_id, later) is None

    async def test_an_account_that_never_woke_counts_from_its_birth(
        self, async_session: AsyncSession
    ) -> None:
        born = _NOW - timedelta(hours=5)
        user_id = await self._resting(async_session, ended=None, born_at=born)

        assert await ResidentRepository(async_session).rests_since(user_id, _NOW) == born

    async def test_an_account_nothing_may_wake_has_no_such_instant(
        self, async_session: AsyncSession
    ) -> None:
        paused = await self._resting(async_session, ended=None, paused_at=_NOW)
        off = await self._resting(async_session, ended=None, enabled=False)
        ordinary = await _account(async_session)

        for user_id in (paused, off, ordinary):
            assert await ResidentRepository(async_session).rests_since(user_id, _NOW) is None

    async def test_who_rests_is_listed_with_its_last_reading(
        self, async_session: AsyncSession
    ) -> None:
        resting = await self._resting(async_session, ended=timedelta(hours=1))
        await _due(async_session)  # due already
        await self._resting(async_session, ended=None, paused_at=_NOW)
        # Its wake is already the soonest one its minimal rest allows.
        await self._resting(
            async_session,
            ended=timedelta(seconds=60),
            next_wake_at=_NOW + timedelta(seconds=840),
        )

        found = await ResidentRepository(async_session).resting(_NOW)

        assert found == [(resting, _NOW - timedelta(days=1))]


def _recovered() -> float:
    return float(
        lia_orphan_work_recovered_total.labels(work=OrphanWork.RESIDENT_SESSION)._value.get()
    )


class TestAWorkerThatDied:
    @pytest.fixture(autouse=True)
    def on_the_tests_session(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        @asynccontextmanager
        async def session() -> AsyncIterator[AsyncSession]:
            yield async_session

        monkeypatch.setattr(module, "get_db_context", session)
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)

    async def _claimed_by(self, db: AsyncSession, boot: uuid.UUID, **fields: Any) -> Claimed:
        await _due(db, **fields)
        (claim,) = await ResidentRepository(db).claim_due(_NOW, boot, 5)
        return claim

    async def test_a_session_a_dead_worker_held_is_closed_abandoned_and_wakes_again(
        self, async_session: AsyncSession, async_engine: AsyncEngine, attester: object
    ) -> None:
        dead = uuid.uuid4()
        async with living(database_url_of(async_engine), dead):
            claim = await self._claimed_by(async_session, dead, failures_in_a_row=1)
        before = _recovered()

        assert await free_dead_sessions() == 1

        row = await _row(async_session, claim.user_id)
        assert (row.claim_token, row.worker_boot_id, row.liveness_attested) == (None, None, False)
        assert row.last_ending is SessionEnd.ABANDONED and row.last_ended_at is not None
        # Ended from outside: it says nothing of the model, and the account wakes after
        # the rest its failures already held.
        assert row.failures_in_a_row == 1
        assert row.next_wake_at == row.last_ended_at + timedelta(seconds=1800)
        (session,) = await _sessions(async_session, claim.user_id)
        assert (session.ending, session.ended_at) == (SessionEnd.ABANDONED, row.last_ended_at)
        assert _recovered() == before + 1
        assert await free_dead_sessions() == 0

    async def test_a_dead_workers_sessions_alone_are_freed(
        self, async_session: AsyncSession, async_engine: AsyncEngine, attester: object
    ) -> None:
        """Two workers attested at their claim: one dies, the other one's session goes on."""
        dead, alive = uuid.uuid4(), uuid.uuid4()
        async with living(database_url_of(async_engine), alive):
            async with living(database_url_of(async_engine), dead):
                theirs = await self._claimed_by(async_session, dead)
            running = await self._claimed_by(async_session, alive)

            assert await free_dead_sessions() == 1

        assert (await _row(async_session, theirs.user_id)).claim_token is None
        kept = await _row(async_session, running.user_id)
        assert (kept.claim_token, kept.liveness_attested) == (running.claim_token, True)

    async def test_its_stale_owner_can_no_longer_release_it(
        self, async_session: AsyncSession, async_engine: AsyncEngine, attester: object
    ) -> None:
        dead = uuid.uuid4()
        async with living(database_url_of(async_engine), dead):
            claim = await self._claimed_by(async_session, dead)
        await free_dead_sessions()

        released = await ResidentRepository(async_session).release(
            claim, SessionReport(SessionEnd.RESTED, rest_asked_seconds=7200), now=_NOW
        )

        assert released is False
        assert (await _row(async_session, claim.user_id)).last_ending is SessionEnd.ABANDONED

    async def test_a_living_workers_session_is_left_alone(
        self, async_session: AsyncSession, async_engine: AsyncEngine, attester: object
    ) -> None:
        alive = uuid.uuid4()
        async with living(database_url_of(async_engine), alive):
            claim = await self._claimed_by(async_session, alive)

            assert await free_dead_sessions() == 0

            assert (await _row(async_session, claim.user_id)).claim_token == claim.claim_token

    async def test_a_claim_no_server_attested_waits_for_an_operator(
        self, async_session: AsyncSession, attester: object
    ) -> None:
        """Claimed by a boot that held no lock: nothing ever attested it alive, never an age."""
        claim = await self._claimed_by(async_session, uuid.uuid4())
        row = await _row(async_session, claim.user_id)
        row.claimed_at = _NOW - timedelta(days=30)
        await async_session.flush()

        assert await free_dead_sessions() == 0

        assert (await _row(async_session, claim.user_id)).claim_token == claim.claim_token

    async def test_only_what_the_server_attested_is_freed_whatever_boot_is_named(
        self, async_session: AsyncSession
    ) -> None:
        """The statement that frees holds the rule itself, whoever decided the boot dead."""
        boot = uuid.uuid4()
        claim = await self._claimed_by(async_session, boot)

        freed = await ResidentRepository(async_session).free_claims_of(frozenset({boot}), _NOW)

        assert freed == 0
        assert (await _row(async_session, claim.user_id)).claim_token == claim.claim_token
        assert await ResidentRepository(async_session).free_claims_of(frozenset(), _NOW) == 0

    async def test_this_workers_own_sessions_are_never_freed_by_itself(
        self, async_session: AsyncSession, attester: object
    ) -> None:
        claim = await self._claimed_by(async_session, WORKER_BOOT_ID)

        assert await free_dead_sessions() == 0

        row = await _row(async_session, claim.user_id)
        assert (row.claim_token, row.liveness_attested) == (claim.claim_token, True)

    async def test_a_session_of_this_worker_that_no_task_runs_is_freed_by_it(
        self, async_session: AsyncSession
    ) -> None:
        """Its release could not be written: this process knows what it runs, no attestation needed."""
        lost = await self._claimed_by(async_session, WORKER_BOOT_ID)
        held = await self._claimed_by(async_session, WORKER_BOOT_ID)
        elsewhere = await self._claimed_by(async_session, uuid.uuid4())

        assert await free_lost_sessions({held.claim_token}) == 1

        row = await _row(async_session, lost.user_id)
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.ABANDONED)
        for kept in (held, elsewhere):
            assert (await _row(async_session, kept.user_id)).claim_token == kept.claim_token

    async def test_switched_off_nothing_is_freed(
        self,
        async_session: AsyncSession,
        async_engine: AsyncEngine,
        attester: object,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        dead = uuid.uuid4()
        async with living(database_url_of(async_engine), dead):
            claim = await self._claimed_by(async_session, dead)
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)

        assert await free_dead_sessions() == 0

        assert (await _row(async_session, claim.user_id)).claim_token == claim.claim_token

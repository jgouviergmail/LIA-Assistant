"""The administration's acts on a lived-in account, on a real server (spec 2026-12-22).

An administrator declares an account lived in, pauses it, resumes it and wakes it now.
Each act that changes something writes one line of the admin audit log; an act that
changes nothing writes none. What is proven here is what the rows say afterwards, and
which accounts the repository then reads as due.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ResourceConflictError, ResourceNotFoundError, ValidationError
from src.core.security.utils import decrypt_data
from src.domains.resident.admin_service import Actor, ResidentAdminService
from src.domains.resident.authority import lived_in
from src.domains.resident.models import Resident, ResidentNote, ResidentSession
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.users.models import AdminAuditLog, User

pytestmark = pytest.mark.integration


async def _user(session: AsyncSession, **flags: object) -> User:
    values: dict[str, object] = {
        "email": f"resident_admin_{uuid.uuid4().hex[:8]}@test.local",
        "hashed_password": "x",
        "is_active": True,
        "is_verified": True,
        "is_superuser": False,
        "full_name": "An account",
    }
    user = User(**{**values, **flags})
    session.add(user)
    await session.flush()
    return user


async def _actor(session: AsyncSession) -> Actor:
    admin = await _user(session, is_superuser=True)
    return Actor(user_id=admin.id, ip_address="203.0.113.7", user_agent="pytest")


async def _audit(session: AsyncSession) -> list[AdminAuditLog]:
    rows = await session.execute(select(AdminAuditLog).order_by(AdminAuditLog.created_at))
    return list(rows.scalars().all())


def _recent(instant: datetime | None) -> bool:
    return instant is not None and abs(datetime.now(UTC) - instant) < timedelta(seconds=30)


class TestDeclaringAnAccountLivedIn:
    async def test_enabling_sets_the_first_wake_and_is_audited(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)

        resident = await ResidentAdminService(async_session).set_enabled(actor, user.id, True)

        assert resident.enabled is True
        assert _recent(resident.born_at) and _recent(resident.next_wake_at)
        assert _recent(resident.last_read_at)
        assert resident.wake_trigger is WakeTrigger.BIRTH
        assert await lived_in(async_session, user.id) is True
        (line,) = await _audit(async_session)
        assert (line.action, line.resource_type, line.resource_id) == (
            "resident_enabled",
            "resident",
            user.id,
        )
        assert (line.admin_user_id, line.ip_address, line.user_agent) == (
            actor.user_id,
            "203.0.113.7",
            "pytest",
        )

    async def test_enabling_an_administrator_account_is_refused(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        superuser = await _user(async_session, is_superuser=True)

        with pytest.raises(ValidationError):
            await ResidentAdminService(async_session).set_enabled(actor, superuser.id, True)

        assert await ResidentRepository(async_session).get(superuser.id) is None
        assert await _audit(async_session) == []

    @pytest.mark.parametrize("deleted", [False, True], ids=["unknown", "deleted"])
    async def test_an_account_that_is_not_there_cannot_be_declared(
        self, async_session: AsyncSession, deleted: bool
    ) -> None:
        actor = await _actor(async_session)
        target = uuid.uuid4()
        if deleted:
            gone = await _user(
                async_session, is_active=False, deleted_at=datetime(2026, 12, 1, tzinfo=UTC)
            )
            target = gone.id

        with pytest.raises(ResourceNotFoundError):
            await ResidentAdminService(async_session).set_enabled(actor, target, True)

    async def test_enabling_twice_is_one_act(self, async_session: AsyncSession) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        first = await service.set_enabled(actor, user.id, True)
        born, wake = first.born_at, first.next_wake_at

        again = await service.set_enabled(actor, user.id, True)

        assert (again.born_at, again.next_wake_at) == (born, wake)
        assert len(await _audit(async_session)) == 1

    async def test_disabling_keeps_the_row_and_the_notebook(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)
        async_session.add(ResidentNote(user_id=user.id, position=0, text_encrypted="sealed"))
        await async_session.flush()

        resident = await service.set_enabled(actor, user.id, False)

        assert resident.enabled is False and resident.born_at is not None
        assert await lived_in(async_session, user.id) is False
        notes = await async_session.scalar(
            select(func.count()).select_from(ResidentNote).where(ResidentNote.user_id == user.id)
        )
        assert notes == 1
        assert [line.action for line in await _audit(async_session)] == [
            "resident_enabled",
            "resident_disabled",
        ]

    async def test_an_account_never_declared_has_nothing_to_switch_off(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)

        with pytest.raises(ResourceNotFoundError):
            await ResidentAdminService(async_session).set_enabled(actor, user.id, False)

    async def test_disabling_twice_is_one_act(self, async_session: AsyncSession) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)
        await service.set_enabled(actor, user.id, False)

        await service.set_enabled(actor, user.id, False)

        assert [line.action for line in await _audit(async_session)] == [
            "resident_enabled",
            "resident_disabled",
        ]

    async def test_switching_back_on_after_a_session_is_an_administrators_wake(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        first = await service.set_enabled(actor, user.id, True)
        born = first.born_at
        # A session ran, then the account was switched off while it slept until tomorrow.
        first.last_ending, first.last_ended_at = SessionEnd.RESTED, datetime.now(UTC)
        first.wake_trigger = None
        first.next_wake_at = datetime.now(UTC) + timedelta(days=1)
        await async_session.flush()
        await service.set_enabled(actor, user.id, False)

        again = await service.set_enabled(actor, user.id, True)

        assert again.born_at == born
        assert _recent(again.next_wake_at) and again.wake_trigger is WakeTrigger.MANUAL


class TestPausingAndResuming:
    async def test_a_pause_keeps_its_reason_sealed_and_out_of_the_audit(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)

        resident = await service.pause(actor, user.id, "  until the review of its mails  ")

        assert _recent(resident.paused_at)
        assert resident.pause_note_encrypted is not None
        assert "review" not in resident.pause_note_encrypted
        assert decrypt_data(resident.pause_note_encrypted) == "until the review of its mails"
        line = (await _audit(async_session))[-1]
        assert line.action == "resident_paused"
        assert "review" not in str(line.details)

    async def test_a_pause_with_no_reason_stores_none(self, async_session: AsyncSession) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)

        resident = await service.pause(actor, user.id, "   ")

        assert resident.paused_at is not None and resident.pause_note_encrypted is None

    async def test_pausing_again_is_an_act_only_when_the_reason_changes(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)
        first = await service.pause(actor, user.id, "a reason")
        paused_at = first.paused_at

        again = await service.pause(actor, user.id, " a reason ")

        assert again.paused_at == paused_at
        assert [line.action for line in await _audit(async_session)] == [
            "resident_enabled",
            "resident_paused",
        ]

        told = await service.pause(actor, user.id, None)

        # Its reason taken back is a change, and the pause began when it began.
        assert (told.paused_at, told.pause_note_encrypted) == (paused_at, None)
        assert [line.action for line in await _audit(async_session)][-1] == "resident_paused"
        assert len(await _audit(async_session)) == 3

    async def test_a_paused_account_is_not_due(self, async_session: AsyncSession) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)
        tomorrow = datetime.now(UTC) + timedelta(days=1)
        assert [row.user_id for row in await ResidentRepository(async_session).due(tomorrow)] == [
            user.id
        ]

        await service.pause(actor, user.id, None)

        assert await ResidentRepository(async_session).due(tomorrow) == []

    async def test_resuming_clears_the_pause_and_its_reason(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)
        await service.pause(actor, user.id, "a reason")

        resident = await service.resume(actor, user.id)

        assert resident.paused_at is None and resident.pause_note_encrypted is None
        assert [line.action for line in await _audit(async_session)][-1] == "resident_resumed"

    async def test_resuming_an_account_that_runs_is_no_act(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)

        await service.resume(actor, user.id)

        assert [line.action for line in await _audit(async_session)] == ["resident_enabled"]

    @pytest.mark.parametrize("act", ["pause", "resume", "wake_now"])
    async def test_an_account_never_declared_cannot_be_acted_on(
        self, async_session: AsyncSession, act: str
    ) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        acts: dict[str, Callable[[], Awaitable[Resident]]] = {
            "pause": lambda: service.pause(actor, user.id, None),
            "resume": lambda: service.resume(actor, user.id),
            "wake_now": lambda: service.wake_now(actor, user.id),
        }

        with pytest.raises(ResourceNotFoundError):
            await acts[act]()


class TestWakingNow:
    async def _asleep_until_tomorrow(self, session: AsyncSession, actor: Actor) -> Resident:
        user = await _user(session)
        resident = await ResidentAdminService(session).set_enabled(actor, user.id, True)
        resident.last_ending, resident.last_ended_at = SessionEnd.RESTED, datetime.now(UTC)
        resident.wake_trigger = None
        resident.next_wake_at = datetime.now(UTC) + timedelta(days=1)
        await session.flush()
        return resident

    async def test_it_brings_a_later_wake_to_now_and_says_who_did(
        self, async_session: AsyncSession
    ) -> None:
        actor = await _actor(async_session)
        asleep = await self._asleep_until_tomorrow(async_session, actor)

        resident = await ResidentAdminService(async_session).wake_now(actor, asleep.user_id)

        assert _recent(resident.next_wake_at) and resident.wake_trigger is WakeTrigger.MANUAL
        assert [line.action for line in await _audit(async_session)][-1] == "resident_woken"

    async def test_a_first_wake_stays_a_birth(self, async_session: AsyncSession) -> None:
        actor = await _actor(async_session)
        user = await _user(async_session)
        service = ResidentAdminService(async_session)
        await service.set_enabled(actor, user.id, True)

        resident = await service.wake_now(actor, user.id)

        assert resident.wake_trigger is WakeTrigger.BIRTH

    @pytest.mark.parametrize("state", ["paused", "switched off", "promoted"])
    async def test_an_account_that_may_not_run_is_not_woken(
        self, async_session: AsyncSession, state: str
    ) -> None:
        actor = await _actor(async_session)
        asleep = await self._asleep_until_tomorrow(async_session, actor)
        service = ResidentAdminService(async_session)
        if state == "paused":
            await service.pause(actor, asleep.user_id, None)
        elif state == "switched off":
            await service.set_enabled(actor, asleep.user_id, False)
        else:
            account = await async_session.get(User, asleep.user_id)
            assert account is not None
            account.is_superuser = True
            await async_session.flush()
        wake_before = asleep.next_wake_at

        with pytest.raises(ResourceConflictError):
            await service.wake_now(actor, asleep.user_id)

        assert asleep.next_wake_at == wake_before

    async def test_an_account_in_session_is_left_alone(self, async_session: AsyncSession) -> None:
        actor = await _actor(async_session)
        asleep = await self._asleep_until_tomorrow(async_session, actor)
        asleep.claim_token, asleep.claimed_at = uuid.uuid4(), datetime.now(UTC)
        asleep.worker_boot_id = uuid.uuid4()
        await async_session.flush()
        wake_before = asleep.next_wake_at
        lines_before = len(await _audit(async_session))

        resident = await ResidentAdminService(async_session).wake_now(actor, asleep.user_id)

        assert resident.next_wake_at == wake_before
        assert len(await _audit(async_session)) == lines_before


class TestARowHeldForAWrite:
    async def test_it_is_read_again_from_the_table(self, async_session: AsyncSession) -> None:
        user = await _user(async_session)
        async_session.add(Resident(user_id=user.id, enabled=True, last_read_at=datetime.now(UTC)))
        await async_session.flush()
        repository = ResidentRepository(async_session)
        remembered = await repository.get(user.id)
        assert remembered is not None and remembered.failures_in_a_row == 0
        # Another writer changed the row meanwhile (a claim, a release): the session that
        # waited behind its lock must decide on what the table holds, not on what it remembers.
        await async_session.execute(
            text("UPDATE residents SET failures_in_a_row = 3 WHERE user_id = :user"),
            {"user": user.id},
        )

        held = await repository.get(user.id, for_update=True)

        assert held is not None and held.failures_in_a_row == 3


class TestWhatIsDue:
    async def test_only_an_account_that_may_run_and_whose_instant_came(
        self, async_session: AsyncSession
    ) -> None:
        now = datetime.now(UTC)
        due = await _user(async_session)
        later = await _user(async_session)
        claimed = await _user(async_session)
        promoted = await _user(async_session, is_superuser=True)
        switched_off = await _user(async_session)
        never_scheduled = await _user(async_session)
        async_session.add_all(
            [
                Resident(user_id=due.id, enabled=True, last_read_at=now, next_wake_at=now),
                Resident(
                    user_id=later.id,
                    enabled=True,
                    last_read_at=now,
                    next_wake_at=now + timedelta(hours=1),
                ),
                Resident(
                    user_id=claimed.id,
                    enabled=True,
                    last_read_at=now,
                    next_wake_at=now,
                    claim_token=uuid.uuid4(),
                    claimed_at=now,
                    worker_boot_id=uuid.uuid4(),
                ),
                Resident(user_id=promoted.id, enabled=True, last_read_at=now, next_wake_at=now),
                Resident(
                    user_id=switched_off.id, enabled=False, last_read_at=now, next_wake_at=now
                ),
                Resident(user_id=never_scheduled.id, enabled=True, last_read_at=now),
            ]
        )
        await async_session.flush()

        rows = await ResidentRepository(async_session).due(now)

        assert [row.user_id for row in rows] == [due.id]

    async def test_the_longest_overdue_comes_first(self, async_session: AsyncSession) -> None:
        now = datetime.now(UTC)
        recent = await _user(async_session)
        old = await _user(async_session)
        async_session.add_all(
            [
                Resident(
                    user_id=recent.id,
                    enabled=True,
                    last_read_at=now,
                    next_wake_at=now - timedelta(minutes=1),
                ),
                Resident(
                    user_id=old.id,
                    enabled=True,
                    last_read_at=now,
                    next_wake_at=now - timedelta(hours=1),
                ),
            ]
        )
        await async_session.flush()

        rows = await ResidentRepository(async_session).due(now)

        assert [row.user_id for row in rows] == [old.id, recent.id]


class TestTheJournalOfSessions:
    async def test_a_page_is_newest_first_with_the_exact_total(
        self, async_session: AsyncSession
    ) -> None:
        user = await _user(async_session)
        other = await _user(async_session)
        start = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
        for index in range(3):
            async_session.add(
                ResidentSession(
                    user_id=user.id,
                    trigger=WakeTrigger.CLOCK,
                    started_at=start + timedelta(hours=index),
                    ended_at=start + timedelta(hours=index, minutes=5),
                    ending=SessionEnd.RESTED,
                    run_id=f"run-{index}",
                )
            )
        async_session.add(
            ResidentSession(
                user_id=other.id, trigger=WakeTrigger.BIRTH, started_at=start, run_id="other"
            )
        )
        await async_session.flush()
        repository = ResidentRepository(async_session)

        first_page, total = await repository.sessions_page(user.id, page=1, page_size=2)
        second_page, _ = await repository.sessions_page(user.id, page=2, page_size=2)

        assert total == 3
        assert [row.run_id for row in first_page] == ["run-2", "run-1"]
        assert [row.run_id for row in second_page] == ["run-0"]

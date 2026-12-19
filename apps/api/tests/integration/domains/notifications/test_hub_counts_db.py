"""The hub badge and the page it describes count the SAME set.

Against a real PostgreSQL, because that is the only place the question can be
settled: two SQL filters that look alike in review can still disagree on NULLs,
on a join, or on a row another test inserted.

The invariant under test is not "the number is 7". It is that
``count_history_for_user`` and the total ``get_history`` returns are ONE
implementation — the page now delegates to the counter rather than repeating
its filter, so a filter added to one can no longer be missing from the other.
That is the defect class ADR-185 names: a figure shown to the reader is a
claim, and two claims about one set is one claim too many.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.local_day import local_day_bounds
from src.domains.heartbeat.models import HeartbeatNotification
from src.domains.heartbeat.repository import HeartbeatNotificationRepository
from src.domains.interests.models import InterestNotification, UserInterest
from src.domains.interests.notification_repository import InterestNotificationRepository
from src.domains.reminders.models import Reminder
from src.domains.reminders.repository import ReminderRepository
from src.domains.scheduled_actions.models import ScheduledAction
from src.domains.scheduled_actions.repository import ScheduledActionRepository
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.repository import WorkboardRepository
from src.infrastructure.database.day_tally import DayTally

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

# A zone far from UTC: Auckland is UTC+13 in December, its midnight 11:00 UTC the day
# BEFORE. A day cut at UTC midnight would count the wrong rows (owner request 2026-12-18).
_ZONE = ZoneInfo("Pacific/Auckland")
_START, _END = local_day_bounds(date(2026, 12, 18), _ZONE)
_DAY = (_START, _END)


async def _make_user(db: AsyncSession) -> uuid.UUID:
    """A user row the foreign keys can point at."""
    from src.domains.users.models import User

    user = User(
        email=f"hub-counts-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="x" * 60,
        full_name="Hub Counts",
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    await db.flush()
    return user.id


class TestHeartbeatCountsAgreeWithItsPage:
    async def test_the_badge_and_the_page_report_the_same_total(
        self, db_session: AsyncSession
    ) -> None:
        user_id = await _make_user(db_session)
        repo = HeartbeatNotificationRepository(db_session)

        for index in range(13):
            db_session.add(
                HeartbeatNotification(
                    user_id=user_id,
                    run_id=f"run-{uuid.uuid4().hex[:12]}",
                    content=f"notification {index}",
                    content_hash=f"hash-{index}",
                    sources_used="test",
                )
            )
        await db_session.flush()

        counted = await repo.count_history_for_user(user_id)
        # A page far smaller than the set: the total must describe the SET.
        page, page_total = await repo.get_history(user_id, limit=5)

        assert counted == 13
        assert page_total == counted
        assert len(page) == 5

    async def test_an_empty_history_counts_zero_not_none(self, db_session: AsyncSession) -> None:
        user_id = await _make_user(db_session)

        assert (
            await HeartbeatNotificationRepository(db_session).count_history_for_user(user_id) == 0
        )

    async def test_another_account_is_never_counted(self, db_session: AsyncSession) -> None:
        """The count is scoped, like the page it describes."""
        mine = await _make_user(db_session)
        theirs = await _make_user(db_session)
        repo = HeartbeatNotificationRepository(db_session)

        db_session.add(
            HeartbeatNotification(
                user_id=theirs,
                run_id=f"run-{uuid.uuid4().hex[:12]}",
                content="not mine",
                content_hash="hash-theirs",
                sources_used="test",
            )
        )
        await db_session.flush()

        assert await repo.count_history_for_user(mine) == 0
        assert await repo.count_history_for_user(theirs) == 1


class TestInterestCountsAgreeWithItsPage:
    async def test_the_badge_and_the_page_report_the_same_total(
        self, db_session: AsyncSession
    ) -> None:
        user_id = await _make_user(db_session)
        interest = UserInterest(
            user_id=user_id,
            topic="astronomy",
            category="science",
            status="active",
            last_mentioned_at=datetime.now(UTC),
        )
        db_session.add(interest)
        await db_session.flush()

        repo = InterestNotificationRepository(db_session)
        for index in range(7):
            db_session.add(
                InterestNotification(
                    user_id=user_id,
                    interest_id=interest.id,
                    run_id=f"run-{uuid.uuid4().hex[:12]}",
                    content_hash=f"hash-{index}",
                    source="perplexity",
                )
            )
        await db_session.flush()

        counted = await repo.count_history_for_user(user_id)
        page, page_total = await repo.get_history(user_id, limit=3)

        assert counted == 7
        assert page_total == counted
        assert len(page) == 3

    async def test_another_account_is_never_counted(self, db_session: AsyncSession) -> None:
        mine = await _make_user(db_session)

        assert await InterestNotificationRepository(db_session).count_history_for_user(mine) == 0


def _notification(user_id: uuid.UUID, at: datetime) -> HeartbeatNotification:
    return HeartbeatNotification(
        user_id=user_id,
        run_id=f"run-{uuid.uuid4().hex[:12]}",
        content="a notification",
        content_hash=f"hash-{uuid.uuid4().hex[:8]}",
        sources_used="test",
        created_at=at,
    )


class TestTheTodayCountIsThePersonsDay:
    """The « today » pill: the rows of the SAME set dated on the person's local day."""

    async def test_the_day_is_cut_at_the_person_s_midnights(self, db_session: AsyncSession) -> None:
        user_id = await _make_user(db_session)
        minute = timedelta(minutes=1)
        for at in (_START - minute, _START, _END - minute, _END):
            db_session.add(_notification(user_id, at))
        await db_session.flush()

        tally = await HeartbeatNotificationRepository(db_session).tally_history_for_user(
            user_id, _DAY
        )

        # Half-open: the eve and the next midnight belong to the neighbouring days.
        assert tally == DayTally(total=4, today=2)

    async def test_an_empty_section_tallies_zero_twice(self, db_session: AsyncSession) -> None:
        user_id = await _make_user(db_session)

        tally = await HeartbeatNotificationRepository(db_session).tally_history_for_user(
            user_id, _DAY
        )

        assert tally == DayTally(total=0, today=0)

    async def test_the_tally_and_the_count_describe_one_set(self, db_session: AsyncSession) -> None:
        mine = await _make_user(db_session)
        theirs = await _make_user(db_session)
        db_session.add_all([_notification(mine, _START), _notification(theirs, _START)])
        await db_session.flush()
        repo = HeartbeatNotificationRepository(db_session)

        tally = await repo.tally_history_for_user(mine, _DAY)

        assert tally == DayTally(total=1, today=1)
        assert tally.total == await repo.count_history_for_user(mine)

    async def test_a_reminder_counts_today_when_it_rings_today_and_still_waits(
        self, db_session: AsyncSession
    ) -> None:
        user_id = await _make_user(db_session)

        def reminder(at: datetime, status: str) -> Reminder:
            return Reminder(
                user_id=user_id,
                content="call",
                original_message="remind me",
                recurrence={},
                status=status,
                trigger_at=at,
                user_timezone="Pacific/Auckland",
            )

        db_session.add_all(
            [
                reminder(_START + timedelta(hours=9), "pending"),
                reminder(_END + timedelta(hours=9), "pending"),
                # Cancelled: in neither figure, like the section's page.
                reminder(_START + timedelta(hours=10), "cancelled"),
            ]
        )
        await db_session.flush()

        tally = await ReminderRepository(db_session).tally_pending_for_user(user_id, _DAY)

        assert tally == DayTally(total=2, today=1)

    async def test_a_routine_counts_today_only_when_it_will_run_today(
        self, db_session: AsyncSession
    ) -> None:
        user_id = await _make_user(db_session)
        daily = {
            "freq": "daily",
            "interval": 1,
            "anchor_date": "2026-12-01",
            "times": {"mode": "at", "at": [{"hour": 8, "minute": 0}]},
        }

        def routine(at: datetime, *, enabled: bool = True) -> ScheduledAction:
            return ScheduledAction(
                user_id=user_id,
                title="morning",
                action_prompt="say hello",
                user_timezone="Pacific/Auckland",
                recurrence=daily,
                next_trigger_at=at,
                is_enabled=enabled,
            )

        db_session.add_all(
            [
                routine(_START + timedelta(hours=8)),
                routine(_END + timedelta(hours=8)),
                # Paused: still the person's routine (the total), but it will not run.
                routine(_START + timedelta(hours=9), enabled=False),
            ]
        )
        await db_session.flush()

        tally = await ScheduledActionRepository(db_session).tally_for_user(user_id, _DAY)

        assert tally == DayTally(total=3, today=1)

    async def test_a_ticket_counts_today_when_it_falls_due_today(
        self, db_session: AsyncSession
    ) -> None:
        user_id = await _make_user(db_session)
        now = _START + timedelta(hours=12)

        def ticket(due: datetime) -> WorkboardTicket:
            return WorkboardTicket(
                id=uuid.uuid4(),
                owner_user_id=user_id,
                title="file the return",
                status="waiting",
                created_at=now - timedelta(days=5),
                status_changed_at=now - timedelta(days=5),
                due_at=due,
            )

        # Both late, so both need the person; one fell due today, one yesterday.
        db_session.add_all(
            [ticket(_START + timedelta(hours=1)), ticket(_START - timedelta(hours=1))]
        )
        await db_session.flush()

        tally = await WorkboardRepository(db_session).tally_needs_me(user_id, now, _DAY)

        assert tally == DayTally(total=2, today=1)

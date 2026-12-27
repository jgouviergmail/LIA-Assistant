"""What a wake packet reads, and the mark a reading leaves, on a real server.

The facts of an account are read in one short session, then the door and the ceilings are
asked. A reading moves ``last_read_at`` forward to the newest arrival it counted — never to
the clock: nothing it showed is shown twice, and a message written before the reading by a
transaction that commits after it, however late, is read at the next wake.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE, RESIDENT_READ_TRAIL_SECONDS
from src.core.conversation_selection import ConversationSelection
from src.core.exceptions import CacheError
from src.core.security.utils import encrypt_data
from src.domains.agents.api import resident_reading
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import ConversationMessage
from src.domains.resident import wake_packet
from src.domains.resident.notebook import Notebook
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.resident.wake_packet import NoAccountToWakeError, mark_read, read_wake_facts
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.domains.users.models import User
from src.infrastructure.resident.assistant_gateway import (
    Arrivals,
    TurnOutcome,
    TurnReading,
)
from tests.helpers.resident_door import door_installed

pytestmark = pytest.mark.integration

_READ_AT = datetime(2026, 4, 4, 1, 30, tzinfo=UTC)
_NOW = _READ_AT + timedelta(hours=6)
_TRAIL = timedelta(seconds=RESIDENT_READ_TRAIL_SECONDS)
_NOTHING = Arrivals(0, (), None)


class _Door:
    """A door that records what it is asked and reads arrivals for real."""

    def __init__(self) -> None:
        self.asked: list[tuple[uuid.UUID, datetime, int]] = []
        self.waiting_fails_with: Exception | None = None

    async def speak(self, _: Any) -> TurnReading:
        return TurnReading(TurnOutcome.BUSY)

    async def waiting(self, _: uuid.UUID) -> tuple[Any, ...]:
        if self.waiting_fails_with is not None:
            raise self.waiting_fails_with
        return ()

    async def arrivals(self, user_id: uuid.UUID, since: datetime, shown: int) -> Arrivals:
        self.asked.append((user_id, since, shown))
        return await resident_reading.arrivals(user_id, since, shown)

    async def read(self, *_: Any) -> None:
        return None


@pytest.fixture
def door(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Door]:
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    async def allowed(_: object) -> UsageLimitCheckResult:
        return UsageLimitCheckResult(True, UsageLimitStatus.OK, None, None)

    for module in (wake_packet, resident_reading):
        monkeypatch.setattr(module, "get_db_context", session)
    monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(allowed))
    stub = _Door()
    with door_installed(stub):
        yield stub


async def _resident(session: AsyncSession, **account: Any) -> uuid.UUID:
    values: dict[str, Any] = {
        "email": f"resident_wake_{uuid.uuid4().hex[:8]}@example.com",
        "hashed_password": "x",
        "is_active": True,
        "is_verified": True,
        "is_superuser": False,
        "full_name": "Camille Martin",
        "timezone": "Pacific/Auckland",
        "language": "fr",
    }
    user = User(**{**values, **account})
    session.add(user)
    await session.flush()
    row = await ResidentRepository(session).ensure(user.id, now=_READ_AT)
    row.last_read_at = _READ_AT
    await session.flush()
    return user.id


async def _arrive(session: AsyncSession, user_id: uuid.UUID, text: str, at: datetime) -> None:
    main = await ConversationCatalogueService(session).resolve_target(
        user_id, ConversationSelection(), create_primary=True
    )
    assert main is not None
    session.add(
        ConversationMessage(conversation_id=main.id, role="assistant", content=text, created_at=at)
    )
    await session.flush()


class TestTheFacts:
    async def test_the_accounts_own_facts_are_read(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)
        await ConversationCatalogueService(async_session).create_secondary(
            user_id, ConversationCreateRequest(request_id=uuid.uuid4(), title="Jardin")
        )
        await _arrive(async_session, user_id, "Rappel : arroser", _READ_AT + timedelta(hours=1))
        await Notebook(async_session, user_id).write("suivre le rappel")
        row = await ResidentRepository(async_session).get(user_id)
        assert row is not None
        # The previous session ended two hours AFTER the last reading: what arrived
        # meanwhile is read from the reading, never from the session's end.
        ended = _READ_AT + timedelta(hours=2)
        row.last_ending, row.last_ended_at = SessionEnd.RESTED, ended
        row.rest_line_encrypted = encrypt_data("voir si le rappel a sonné")
        await async_session.flush()

        facts = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)

        assert (facts.now, facts.zone, facts.language) == (_NOW, ZoneInfo("Pacific/Auckland"), "fr")
        # The name the account states, whole — never the greeting's first word.
        assert facts.name == "Camille Martin" and facts.addresses[0].startswith("resident_wake_")
        assert (facts.previous_ending, facts.previous_ended_at) == (SessionEnd.RESTED, ended)
        assert facts.line == "voir si le rappel a sonné"
        assert facts.notes == ("suivre le rappel",)
        # The main one first; its own title is the application's, and no gesture uses it.
        assert [one.main for one in facts.discussions] == [True, False]
        assert facts.discussions[1].title == "Jardin"
        assert (facts.arrivals.total, facts.arrivals.shown[0].text) == (1, "Rappel : arroser")
        assert (facts.waiting, facts.ceiling_close) == ((), False)
        # Arrivals are asked since the LAST READING, as many as the setting shows, once:
        # what arrived hours ago has settled.
        assert door.asked == [(user_id, _READ_AT, settings.resident_arrivals_shown)]

    async def test_what_arrived_during_the_previous_session_is_read_at_this_wake(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        """The bench's lesson: a reminder rang mid-session and was never seen."""
        user_id = await _resident(async_session)
        row = await ResidentRepository(async_session).get(user_id)
        assert row is not None
        row.last_ending = SessionEnd.RESTED
        row.last_ended_at = _READ_AT + timedelta(hours=2)
        await async_session.flush()
        # Written after the session's reading and before the session ended.
        await _arrive(async_session, user_id, "Rappel : arroser", _READ_AT + timedelta(hours=1))

        facts = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)

        assert [one.text for one in facts.arrivals.shown] == ["Rappel : arroser"]

    async def test_every_discussion_is_listed_page_after_page_the_main_one_first(
        self, async_session: AsyncSession, door: _Door, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(wake_packet, "CONVERSATION_LIST_DEFAULT_LIMIT", 2)
        user_id = await _resident(async_session)
        catalogue = ConversationCatalogueService(async_session)
        await catalogue.resolve_target(user_id, ConversationSelection(), create_primary=True)
        titles = ["Jardin", "Lectures", "Projets", "Voyages"]
        for title in titles:
            await catalogue.create_secondary(
                user_id, ConversationCreateRequest(request_id=uuid.uuid4(), title=title)
            )

        facts = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)

        assert [one.main for one in facts.discussions] == [True, False, False, False, False]
        assert sorted(str(one.title) for one in facts.discussions[1:]) == titles
        assert len({one.conversation_id for one in facts.discussions}) == 5

    async def test_a_line_it_left_that_can_no_longer_be_read_is_no_line(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        """A seal that no longer opens (the instance's key changed) never fails the wake."""
        user_id = await _resident(async_session)
        row = await ResidentRepository(async_session).get(user_id)
        assert row is not None
        row.rest_line_encrypted = "not a sealed value"
        await async_session.flush()

        assert (await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)).line is None

    async def test_a_question_store_that_cannot_be_read_is_none_never_empty(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)
        door.waiting_fails_with = CacheError(operation="hitl_pending", detail="unavailable")

        facts = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)

        assert facts.waiting is None

    async def test_a_defect_of_the_door_is_not_read_as_an_unreadable_store(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)
        door.waiting_fails_with = RuntimeError("a defect of the door")

        with pytest.raises(RuntimeError):
            await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)

    @pytest.mark.parametrize(
        ("status", "close"),
        [
            (UsageLimitStatus.OK, False),
            (UsageLimitStatus.WARNING, True),
            (UsageLimitStatus.CRITICAL, True),
        ],
    )
    async def test_a_close_ceiling_is_read_from_the_ceilings_own_verdict(
        self,
        async_session: AsyncSession,
        door: _Door,
        monkeypatch: pytest.MonkeyPatch,
        status: UsageLimitStatus,
        close: bool,
    ) -> None:
        user_id = await _resident(async_session)

        async def verdict(_: object) -> UsageLimitCheckResult:
            return UsageLimitCheckResult(True, status, None, None)

        monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(verdict))

        assert (await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)).ceiling_close is close

    @pytest.mark.parametrize("stored", [None, "", "Not/AZone"])
    async def test_an_account_with_no_usable_zone_reads_the_instances_default(
        self, async_session: AsyncSession, door: _Door, stored: str | None
    ) -> None:
        user_id = await _resident(async_session, timezone=stored)

        facts = await read_wake_facts(user_id, WakeTrigger.BIRTH, _NOW)

        assert facts.zone == ZoneInfo(DEFAULT_USER_DISPLAY_TIMEZONE)

    async def test_an_account_that_gave_no_name_has_none(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session, full_name=None)

        assert (await read_wake_facts(user_id, WakeTrigger.BIRTH, _NOW)).name is None

    async def test_an_account_never_declared_has_no_wake(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        with pytest.raises(NoAccountToWakeError):
            await read_wake_facts(uuid.uuid4(), WakeTrigger.CLOCK, _NOW)


class TestTheMark:
    async def _mark(self, session: AsyncSession, user_id: uuid.UUID) -> datetime:
        row = await ResidentRepository(session).get(user_id, for_update=True)
        assert row is not None
        return row.last_read_at

    async def test_a_reading_moves_the_mark_to_the_newest_arrival_it_counted(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)
        newest = _NOW - timedelta(minutes=2)

        await mark_read(async_session, user_id, Arrivals(3, (), newest), _NOW)

        assert await self._mark(async_session, user_id) == newest

    async def test_a_reading_that_saw_nothing_keeps_the_mark_well_behind_the_clock(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)

        await mark_read(async_session, user_id, _NOTHING, _NOW)

        assert await self._mark(async_session, user_id) == _NOW - _TRAIL

    async def test_the_mark_never_moves_back(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)
        newest = _NOW - timedelta(minutes=2)
        await mark_read(async_session, user_id, Arrivals(1, (), newest), _NOW)

        # An older reading replayed, then one that saw nothing a moment later.
        earlier = _NOW - timedelta(hours=2)
        await mark_read(async_session, user_id, Arrivals(1, (), earlier), earlier)
        await mark_read(async_session, user_id, _NOTHING, _NOW)

        assert await self._mark(async_session, user_id) == newest

    async def test_another_accounts_mark_is_left_alone(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        mine, theirs = await _resident(async_session), await _resident(async_session)

        await mark_read(async_session, mine, _NOTHING, _NOW)

        assert await self._mark(async_session, theirs) == _READ_AT

    async def test_what_was_written_before_a_reading_and_committed_after_is_read_next_time(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)
        await _arrive(async_session, user_id, "lu à ce réveil", _NOW - timedelta(minutes=10))
        first = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)
        await mark_read(async_session, user_id, first.arrivals, first.now)
        # Written five minutes BEFORE the reading by a transaction that committed after it
        # (far longer than any settling time), then one written during the session.
        await _arrive(async_session, user_id, "commité après", _NOW - timedelta(minutes=5))
        await _arrive(async_session, user_id, "écrit pendant", _NOW + timedelta(minutes=1))

        second = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW + timedelta(hours=1))

        assert [one.text for one in first.arrivals.shown] == ["lu à ce réveil"]
        assert [one.text for one in second.arrivals.shown] == ["commité après", "écrit pendant"]

    async def test_a_reading_that_saw_nothing_leaves_a_late_commit_ahead_of_its_mark(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        user_id = await _resident(async_session)
        first = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)
        await mark_read(async_session, user_id, first.arrivals, first.now)
        await _arrive(async_session, user_id, "commité après", _NOW - timedelta(minutes=5))

        second = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW + timedelta(hours=1))

        assert first.arrivals.total == 0
        assert [one.text for one in second.arrivals.shown] == ["commité après"]

    async def test_a_cut_reading_marks_past_everything_it_counted(
        self, async_session: AsyncSession, door: _Door
    ) -> None:
        """The rest is the resident's to read in its discussion: it is not announced again."""
        user_id = await _resident(async_session)
        shown = settings.resident_arrivals_shown
        for number in range(shown + 2):
            await _arrive(
                async_session, user_id, f"arrivée {number}", _NOW - timedelta(minutes=40 - number)
            )
        first = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW)
        await mark_read(async_session, user_id, first.arrivals, first.now)

        second = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW + timedelta(hours=1))

        assert (first.arrivals.total, len(first.arrivals.shown)) == (shown + 2, shown)
        assert second.arrivals.total == 0

    async def test_what_a_reading_showed_just_after_it_was_written_is_never_shown_again(
        self, async_session: AsyncSession, door: _Door, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The message is younger than the settling time: the reading waits, reads again, marks it."""
        settle = timedelta(seconds=0.2)
        monkeypatch.setattr(wake_packet, "RESIDENT_READ_SETTLE_SECONDS", settle.total_seconds())
        user_id = await _resident(async_session)
        written = _NOW - timedelta(seconds=0.1)
        await _arrive(async_session, user_id, "écrit à l'instant", written)

        first = await read_wake_facts(user_id, WakeTrigger.ARRIVAL, _NOW)
        await mark_read(async_session, user_id, first.arrivals, first.now)
        second = await read_wake_facts(user_id, WakeTrigger.CLOCK, _NOW + timedelta(hours=1))

        assert [one.text for one in first.arrivals.shown] == ["écrit à l'instant"]
        # Read twice at the first wake (it waited for the message to settle), once at the second.
        assert len(door.asked) == 3
        assert (second.arrivals.total, await self._mark(async_session, user_id)) == (0, written)

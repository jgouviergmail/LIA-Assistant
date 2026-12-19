"""The feed's appointments, tasks and birthdays (ADR-422): one provider read per update, cards
drawn from what it kept, on the person's own days."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import JsonValue

from src.domains.briefing.schemas import TaskItem, TasksData
from src.domains.connectors.birthdays import BirthdayItem
from src.domains.connectors.calendar_access import CalendarAccess
from src.domains.connectors.clients.calendar_lists import OwnedEvents
from src.domains.connectors.models import ConnectorType
from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.sources import birthdays, calendar, tasks
from src.domains.feed.sources.base import SourceContext, source_context
from src.domains.feed.sources.birthdays import BirthdaySource
from src.domains.feed.sources.calendar import EventSource
from src.domains.feed.sources.tasks import TaskSource
from src.domains.users.models import User

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")


def _context(now: datetime) -> SourceContext:
    user = User(email="feed@example.test", hashed_password="x", timezone=PARIS.key)
    return source_context(user, FeedPreferences(), now)


class _Calendar:
    """The provider's read, counted: what the update asked and how many times."""

    def __init__(self, events: list[dict[str, object]], *, cut: bool = False) -> None:
        self.events, self.cut = events, cut
        self.spans: list[Sequence[tuple[str, str]]] = []

    async def read(
        self,
        client: object,
        default_id: str,
        spans: Sequence[tuple[str, str]],
        *,
        bound: int,
        fields: list[str] | None = None,
    ) -> OwnedEvents:
        self.spans.append(spans)
        return OwnedEvents(
            events=[dict(event) for event in self.events],
            calendar_of={"series_1": "work"},
            cut=self.cut,
            calendars=["primary", "work"],
        )


def _install_calendar(monkeypatch: pytest.MonkeyPatch, provider: _Calendar) -> None:
    @asynccontextmanager
    async def door(user_id: object) -> AsyncIterator[CalendarAccess]:
        yield CalendarAccess(
            client=object(), calendar_id="primary", connector_type=ConnectorType.GOOGLE_CALENDAR
        )

    monkeypatch.setattr(calendar, "open_active_calendar", door)
    monkeypatch.setattr(calendar, "read_owned_events", provider.read)


def _event(identifier: str, start: datetime, hours: int = 1) -> dict[str, object]:
    return {
        "id": identifier,
        "summary": "Point d'équipe",
        "location": "Salle 2",
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": (start + timedelta(hours=hours)).isoformat()},
    }


async def test_an_update_reads_the_coming_hours_once_and_keys_each_occurrence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 14, 10, tzinfo=UTC)
    first, second = now + timedelta(hours=2), now + timedelta(hours=20)
    provider = _Calendar(
        [
            _event("series_1", first),
            _event("series_1", second),  # one series, two occurrences
            {"summary": "No id", "start": {"dateTime": first.isoformat()}},
        ]
    )
    _install_calendar(monkeypatch, provider)
    ctx = _context(now)

    kept = await EventSource().prepare(ctx)

    assert provider.spans == [[(now.isoformat(), ctx.upcoming_until.isoformat())]]
    result = await EventSource().read(ctx, kept)
    assert [card.item_key for card in result.cards] == [
        f"series_1:{first.isoformat()}",
        f"series_1:{second.isoformat()}",
    ]
    assert result.total == 2 and not result.truncated
    card = result.cards[0]
    assert (card.title, card.excerpt) == ("Point d'équipe", "Salle 2")
    assert card.target is not None and card.target.params == {
        "id": "series_1",
        "calendar_id": "work",
        "start_at": first.isoformat(),
    }


async def test_a_display_leaves_out_what_is_over_and_a_cut_read_has_no_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 14, 10, tzinfo=UTC)
    provider = _Calendar(
        [_event("early", now + timedelta(minutes=30)), _event("late", now + timedelta(hours=5))],
        cut=True,
    )
    _install_calendar(monkeypatch, provider)
    kept = await EventSource().prepare(_context(now))

    later = await EventSource().read(_context(now + timedelta(hours=3)), kept)

    assert [card.item_key.split(":")[0] for card in later.cards] == ["late"]
    assert later.total is None and later.truncated


@pytest.mark.parametrize("kept", [None, {"events": "x"}, {"events": [], "cut": False, "more": 1}])
async def test_an_unreadable_kept_answer_is_unavailable(kept: JsonValue) -> None:
    result = await EventSource().read(_context(datetime(2026, 12, 14, tzinfo=UTC)), kept)
    assert result.status == "unavailable"


def _task(identifier: str | None, due: date | None, title: str = "Rappeler") -> TaskItem:
    return TaskItem(
        id=identifier,
        list_id="list-1",
        list_name="Perso",
        title=title,
        due_date_iso=due.isoformat() if due else None,
        overdue=False,
    )


async def test_tasks_due_today_or_tomorrow_on_the_persons_days(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 23:30 in Paris: the person's day is still the 14th.
    now = datetime(2026, 12, 14, 22, 30, tzinfo=UTC)
    today = date(2026, 12, 14)
    calls: list[object] = []

    async def fetch(*, user: object, user_tz: ZoneInfo, whole_page: bool) -> TasksData:
        calls.append(whole_page)
        return TasksData(
            items=[
                _task("late", today - timedelta(days=1)),
                _task("today", today),
                _task("tomorrow", today + timedelta(days=1)),
                _task("after", today + timedelta(days=2)),
                _task("undated", None),
                _task(None, today),
            ],
            overdue_count=1,
            partial=False,
            horizon_days=7,
        )

    monkeypatch.setattr(tasks, "fetch_tasks", fetch)
    kept = await TaskSource().prepare(_context(now))
    assert calls == [True]

    tonight = await TaskSource().read(_context(now), kept)
    assert [card.item_key for card in tonight.cards] == [
        f"today:{today.isoformat()}",
        f"tomorrow:{(today + timedelta(days=1)).isoformat()}",
    ]
    # An hour later it is the 15th in Paris: yesterday's due day is no longer « today ».
    after_midnight = await TaskSource().read(_context(now + timedelta(hours=1)), kept)
    assert [card.item_key.split(":")[0] for card in after_midnight.cards] == ["tomorrow"]


async def test_a_birthday_falls_on_the_day_the_door_counts_never_its_birth_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 14, 9, tzinfo=UTC)

    async def fetch(
        user_id: object, user_tz: ZoneInfo, *, horizon_days: int, max_items: int
    ) -> list[BirthdayItem]:
        assert horizon_days == 1
        return [
            BirthdayItem(
                contact_name="Léa",
                date_iso="1990-12-15",
                days_until=1,
                age_at_next=36,
                contact_id="c-1",
            ),
            BirthdayItem(contact_name="Sans année", date_iso="--12-14", days_until=0),
        ]

    monkeypatch.setattr(birthdays, "fetch_upcoming_birthdays", fetch)
    kept = await BirthdaySource().prepare(_context(now))
    result = await BirthdaySource().read(_context(now), kept)

    assert [card.title for card in result.cards] == ["Sans année", "Léa"]
    lea = result.cards[1]
    assert lea.item_key == "c-1:2026-12-15"
    assert lea.facts[0].values == {"on": "2026-12-15", "age": 36}
    nameless = result.cards[0]
    assert "Sans année" not in nameless.item_key and nameless.target is None

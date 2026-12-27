"""The evening pass reads the calendar through the pause, in one read.

Measured 2026-12-08: with a 09–22 window and a four-hour horizon, nothing that
begins between about 01:45 and the first morning pass was ever in front of the
decision before it began. The read is stretched — the SAME single request per
calendar — and what begins in the pause is shown apart, with the pause's bounds,
so the decision knows no later pass can say it.

The clock is pinned in a zone nine hours ahead of UTC: a span computed on UTC
wall hours would land half a day away.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import HEARTBEAT_CONTEXT_CALENDAR_EVENTS_MAX
from src.domains.connectors.calendar_access import CalendarAccess
from src.domains.heartbeat import calendar_context as module
from src.domains.heartbeat.context_aggregator import ContextAggregator
from src.domains.heartbeat.context_prompt import render_context
from src.domains.heartbeat.schemas import HeartbeatContext

pytestmark = pytest.mark.unit

ZONE = ZoneInfo("Asia/Tokyo")
EVENING = datetime(2026, 12, 8, 21, 30, tzinfo=ZONE)
#: Its four hours reach the close (22:00) and stop short of midnight.
DUSK = datetime(2026, 12, 8, 19, 0, tzinfo=ZONE)
MIDDAY = datetime(2026, 12, 8, 13, 0, tzinfo=ZONE)


def _timed(summary: str, day: int, hour: int, minute: int = 0) -> dict[str, Any]:
    start = datetime(2026, 12, day, hour, minute, tzinfo=ZONE)
    return {
        "id": summary,
        "summary": summary,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": start.replace(minute=59).isoformat()},
    }


def _all_day(summary: str, day: int) -> dict[str, Any]:
    return {
        "id": summary,
        "summary": summary,
        "start": {"date": f"2026-12-{day:02d}"},
        "end": {"date": f"2026-12-{day + 1:02d}"},
    }


async def _fetch(
    monkeypatch: pytest.MonkeyPatch, now: datetime, events: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]] | None, list[Any]]:
    """Run the real calendar fetcher at a pinned instant; return it and the spans it asked."""

    class _Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return now.astimezone(tz or UTC)

    asked: list[Any] = []

    async def _read(_client: Any, _default: str, spans: Any, **_: Any) -> SimpleNamespace:
        asked.append(list(spans))
        return SimpleNamespace(events=list(events))

    @asynccontextmanager
    async def _open(_user_id: Any, **_: Any) -> AsyncIterator[CalendarAccess]:
        yield CalendarAccess(client=object(), calendar_id="primary", connector_type=None)

    monkeypatch.setattr(module, "datetime", _Clock)
    monkeypatch.setattr(module, "read_owned_events", _read)
    monkeypatch.setattr("src.domains.connectors.calendar_access.open_active_calendar", _open)
    user = SimpleNamespace(
        timezone="Asia/Tokyo", heartbeat_notify_start_hour=9, heartbeat_notify_end_hour=22
    )
    settings = SimpleNamespace(
        heartbeat_context_calendar_hours=4,
        heartbeat_notification_interval_minutes=30,
        heartbeat_work_enabled=False,
        heartbeat_work_ahead_days=7,
    )
    found = await ContextAggregator(MagicMock())._fetch_calendar(uuid4(), user, settings)
    return found, asked


def _asked_until(asked: list[Any]) -> datetime:
    assert len(asked) == 1 and len(asked[0]) == 1, "one read, one span: no second request"
    return datetime.fromisoformat(asked[0][0][1])


class TestTheRead:
    async def test_an_evening_pass_reads_until_the_first_pass_of_the_morning(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, asked = await _fetch(monkeypatch, EVENING, [_timed("Dinner", 8, 21, 45)])

        assert _asked_until(asked) == datetime(2026, 12, 9, 9, 30, tzinfo=ZONE)

    async def test_a_midday_pass_reads_its_usual_horizon(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        found, asked = await _fetch(monkeypatch, MIDDAY, [_timed("Review", 8, 15)])

        assert _asked_until(asked) == datetime(2026, 12, 8, 17, 0, tzinfo=ZONE)
        assert found is not None and "in_pause" not in found[0]

    async def test_an_event_keeps_the_two_instants_that_place_it_in_time(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The departure advice reads both ends as the provider gave them: a
        key written here under another name would be read as « no end »."""
        review = _timed("Review", 8, 15)

        found, _ = await _fetch(monkeypatch, MIDDAY, [review])

        assert found is not None
        assert (found[0]["start_raw"], found[0]["end_raw"]) == (review["start"], review["end"])


class TestWhatIsKept:
    async def test_what_begins_in_the_pause_is_marked_and_the_rest_is_not(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        found, _ = await _fetch(
            monkeypatch, EVENING, [_timed("Dinner", 8, 21, 45), _timed("Early train", 9, 6, 10)]
        )

        assert found is not None
        marked = {event["summary"]: event.get("in_pause", False) for event in found}
        assert marked == {"Dinner": False, "Early train": True}

    async def test_a_day_long_event_of_tomorrow_waits_for_tomorrow(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """It is still true once the window reopens: nothing forces it into tonight."""
        found, _ = await _fetch(
            monkeypatch,
            DUSK,
            [_all_day("Today all day", 8), _all_day("Tomorrow all day", 9), _timed("Train", 9, 6)],
        )

        assert found is not None
        assert [event["summary"] for event in found] == ["Today all day", "Train"]

    async def test_it_is_shown_once_the_usual_horizon_reaches_its_day(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """As before the stretch: at 21:30 four hours already cross midnight."""
        found, _ = await _fetch(monkeypatch, EVENING, [_all_day("Tomorrow all day", 9)])

        assert found is not None
        assert [event["summary"] for event in found] == ["Tomorrow all day"]
        assert "in_pause" not in found[0]

    async def test_what_is_left_out_takes_no_place_among_the_soonest(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The cut keeps the soonest N of what is SHOWN, not of what was read.

        A day-long event sorts at its day's midnight UTC — 09:00 here — so it
        comes before every start below and would take one of the N places.
        """
        timed = [
            _timed(f"E{i}", 9, 9, 10 + i) for i in range(HEARTBEAT_CONTEXT_CALENDAR_EVENTS_MAX)
        ]

        found, _ = await _fetch(monkeypatch, DUSK, [_all_day("Tomorrow", 9), *timed])

        assert found is not None
        assert [event["summary"] for event in found] == [event["summary"] for event in timed]


class TestWhatTheDecisionReads:
    def _context(self, *events: dict[str, Any]) -> HeartbeatContext:
        return HeartbeatContext(calendar_events=list(events), notify_window=(9, 22))

    def test_the_window_is_stated_as_the_code_enforces_it(self) -> None:
        rendered = render_context(self._context())

        assert "between 09:00 and 22:00" in rendered

    def test_what_begins_in_the_pause_is_shown_apart_with_its_bounds(self) -> None:
        rendered = render_context(
            self._context(
                {"summary": "Dinner", "start": "21:45", "end": "23:00"},
                {
                    "summary": "Early train",
                    "start": "2026-12-09 06:10",
                    "end": "?",
                    "in_pause": True,
                },
            )
        )

        apart = rendered.index("22:00 → 09:00")
        assert rendered.index("Dinner") < apart < rendered.index("Early train")

    def test_nothing_is_announced_apart_when_nothing_begins_in_the_pause(self) -> None:
        rendered = render_context(
            self._context({"summary": "Dinner", "start": "21:45", "end": "23:00"})
        )

        assert "22:00 → 09:00" not in rendered

    def test_a_context_with_no_window_says_nothing_about_one(self) -> None:
        rendered = render_context(HeartbeatContext(calendar_events=[{"summary": "Dinner"}]))

        assert "between" not in rendered

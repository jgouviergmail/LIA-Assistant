"""The agenda of the next days, while the work is on: to prepare for, never to announce.

Read in the SAME one request as the rest of the pass (ADR-414), marked, and shown apart:
the decision never reads an event three days off as imminent, the departure advice never
picks one, and without the work nothing changes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.domains.heartbeat.calendar_context import read_calendar_events
from src.domains.heartbeat.context_prompt import render_context
from src.domains.heartbeat.schemas import HeartbeatContext
from tests.helpers.moment_calendars import calendar_opener, owned_calendar_client

pytestmark = pytest.mark.unit

_OPENER = "src.domains.connectors.calendar_access.open_active_calendar"


def _event(summary: str, starts_in: timedelta) -> dict[str, Any]:
    start = datetime.now(UTC) + starts_in
    return {
        "id": summary,
        "summary": summary,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": (start + timedelta(hours=1)).isoformat()},
    }


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        heartbeat_context_calendar_hours=4, heartbeat_notification_interval_minutes=30
    )


_USER = SimpleNamespace(timezone="Europe/Paris")
_ITEMS = [_event("Soon", timedelta(hours=1)), _event("Dinner", timedelta(days=3))]


class TestTheRead:
    async def test_the_next_days_are_read_in_the_same_request_and_marked_ahead(self) -> None:
        client = owned_calendar_client(_ITEMS)

        with patch(_OPENER, new=calendar_opener(_ITEMS, client=client)):
            events = await read_calendar_events(uuid4(), _USER, _settings(), ahead_days=7)

        assert events is not None
        client.list_events_window.assert_awaited_once()
        marked = {event["summary"]: event.get("ahead", False) for event in events}
        assert marked == {"Soon": False, "Dinner": True}

    async def test_an_event_beyond_the_days_asked_is_not_kept(self) -> None:
        with patch(_OPENER, new=calendar_opener(_ITEMS)):
            events = await read_calendar_events(uuid4(), _USER, _settings(), ahead_days=2)

        assert [event["summary"] for event in events or []] == ["Soon"]

    async def test_without_the_work_the_read_is_the_usual_one(self) -> None:
        with patch(_OPENER, new=calendar_opener(_ITEMS)):
            events = await read_calendar_events(uuid4(), _USER, _settings())

        assert [event["summary"] for event in events or []] == ["Soon"]

    async def test_days_ahead_alone_still_make_a_reading(self) -> None:
        items = [_event("Dinner", timedelta(days=3))]

        with patch(_OPENER, new=calendar_opener(items)):
            events = await read_calendar_events(uuid4(), _USER, _settings(), ahead_days=7)

        assert [(e["summary"], e.get("ahead")) for e in events or []] == [("Dinner", True)]


class TestTheAggregationAsksForThemOnlyWhileTheWorkIsOn:
    @pytest.mark.parametrize(("enabled", "asked"), [(True, 5), (False, 0)])
    async def test_the_days_ahead_follow_the_switch(self, enabled: bool, asked: int) -> None:
        from unittest.mock import AsyncMock, MagicMock

        from src.domains.heartbeat import context_aggregator

        settings = SimpleNamespace(heartbeat_work_enabled=enabled, heartbeat_work_ahead_days=5)
        reader = AsyncMock(return_value=None)

        with patch.object(context_aggregator, "read_calendar_events", new=reader):
            await context_aggregator.ContextAggregator(MagicMock())._fetch_calendar(
                uuid4(), _USER, settings
            )

        assert reader.await_args.kwargs["ahead_days"] == asked


class TestWhatTheDecisionReads:
    @staticmethod
    def _context(*events: dict[str, Any]) -> HeartbeatContext:
        return HeartbeatContext(calendar_events=list(events))

    def test_the_days_ahead_are_shown_apart_and_never_among_the_upcoming(self) -> None:
        text = render_context(
            self._context(
                {"summary": "Soon", "start": "15:00", "end": "16:00"},
                {"summary": "Dinner", "start": "2026-12-29 20:00", "end": "?", "ahead": True},
            )
        )

        upcoming, coming_up = text.split("COMING UP")
        assert "Soon" in upcoming and "Dinner" not in upcoming
        assert "Dinner" in coming_up and "never to announce" in coming_up

    def test_no_section_for_the_days_ahead_when_there_is_none(self) -> None:
        text = render_context(self._context({"summary": "Soon", "start": "15:00", "end": "?"}))

        assert "COMING UP" not in text

    def test_days_ahead_alone_show_no_upcoming_section(self) -> None:
        text = render_context(
            self._context({"summary": "Dinner", "start": "x", "end": "?", "ahead": True})
        )

        assert "UPCOMING CALENDAR EVENTS" not in text
        assert "COMING UP" in text


class TestTheDepartureAdvice:
    async def test_an_event_ahead_is_never_a_departure_target(self) -> None:
        from src.domains.heartbeat.departure import fetch_departure_advice

        start = datetime.now(UTC) + timedelta(hours=5)
        event = {
            "summary": "Far",
            "location": "10 Sample Street, Sampleville",
            "start_raw": {"dateTime": start.isoformat()},
            "end_raw": {"dateTime": (start + timedelta(hours=1)).isoformat()},
            "ahead": True,
        }
        settings = SimpleNamespace(
            heartbeat_departure_enabled=True,
            heartbeat_departure_lookahead_hours=12,
            heartbeat_departure_cache_ttl_seconds=900,
            heartbeat_notification_interval_minutes=30,
            heartbeat_global_cooldown_hours=1,
        )

        with patch("src.domains.heartbeat.departure._plan_route") as plan:
            advice = await fetch_departure_advice(uuid4(), _USER, settings, [event])

        assert advice is None
        plan.assert_not_called()

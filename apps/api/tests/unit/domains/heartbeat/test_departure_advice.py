"""Departure advice: a plan kept, and a window it is said in.

What the first version got wrong, measured 2026-12-08:

- the advice was in front of the decision from the moment the event entered the
  lookahead — up to 150 minutes before the time to leave — and stayed there
  after that time had passed, under a prompt rule calling it time-critical;
- ``arrival_time`` was handed to a DRIVE request, which the Routes client reads
  for TRANSIT alone: the travel time was the traffic of the instant, hours early;
- any location was sent as a destination, a video link included, and a route
  nobody could compute was asked again at every pass — a paid call each time.

The travel time is now a PLAN, computed once and kept until the event starts,
refreshed with the traffic of the moment when the window opens. The advice is
shown only while it can be acted on: from two passes before the time to tell,
until the time to leave.

The clock is pinned and the person lives nine hours ahead of UTC: every time
shown must be theirs.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.config import settings as config_settings
from src.core.i18n import language_scope
from src.domains.connectors.clients.google_routes_client import GoogleRoutesClient
from src.domains.heartbeat import departure
from src.domains.heartbeat.departure import fetch_departure_advice
from src.domains.heartbeat.schemas import HeartbeatContext, HeartbeatDecision

pytestmark = pytest.mark.unit

ZONE = ZoneInfo("Asia/Tokyo")
#: 12:00 in Tokyo, 03:00 UTC.
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=ZONE).astimezone(UTC)
HALF_AN_HOUR = {"routes": [{"duration": "1800s"}]}


@pytest.fixture(autouse=True)
def pinned_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return NOW.astimezone(tz or UTC)

    monkeypatch.setattr(departure, "datetime", _Clock)


def _settings(**overrides: Any) -> SimpleNamespace:
    defaults = {
        "heartbeat_departure_enabled": True,
        "heartbeat_departure_lookahead_hours": 3,
        "heartbeat_departure_cache_ttl_seconds": 900,
        "heartbeat_notification_interval_minutes": 30,
        "heartbeat_global_cooldown_hours": 1,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _user(**overrides: Any) -> SimpleNamespace:
    return SimpleNamespace(timezone="Asia/Tokyo", **overrides)


def _event(
    starts_in: int,
    *,
    lasts: int = 60,
    summary: str = "Client meeting",
    location: str | None = "10 Sample Street, Sampleville",
) -> dict[str, Any]:
    """An event as the aggregator hands it on, starting ``starts_in`` minutes from now."""
    start = NOW + timedelta(minutes=starts_in)
    end = start + timedelta(minutes=lasts)
    return {
        "summary": summary,
        "start": "?",
        "end": "?",
        "location": location,
        "start_raw": {"dateTime": start.isoformat()},
        "end_raw": {"dateTime": end.isoformat()},
    }


def _plan(eta_minutes: int | None, *, computed_minutes_ago: int = 0, told: bool = False) -> str:
    """A kept plan, as the cache holds it."""
    computed_at = NOW - timedelta(minutes=computed_minutes_ago)
    return json.dumps(
        {"eta_minutes": eta_minutes, "computed_at": computed_at.isoformat(), "told": told}
    )


def _redis(cached: str | None = None, *, seconds_left: int = 4800) -> MagicMock:
    redis = MagicMock()
    redis.get = AsyncMock(return_value=cached)
    redis.set = AsyncMock()
    redis.ttl = AsyncMock(return_value=seconds_left)
    return redis


def _location_service() -> MagicMock:
    service = MagicMock()
    service.get_effective_location_for_proactive = AsyncMock(
        return_value=SimpleNamespace(lat=35.68, lon=139.76, source="home")
    )
    return service


@contextmanager
def _providers(
    cache: MagicMock, route: dict[str, Any] | Exception = HALF_AN_HOUR
) -> Iterator[MagicMock]:
    """The cache, the home location and Routes replaced; yields the Routes client."""
    routes_client = MagicMock()
    routes_client.compute_route = AsyncMock(
        side_effect=route if isinstance(route, Exception) else None,
        return_value=None if isinstance(route, Exception) else route,
    )
    routes_client.close = AsyncMock()
    with (
        patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=cache)),
        patch(
            "src.domains.users.user_location_service.UserLocationService",
            return_value=_location_service(),
        ),
        patch(
            "src.domains.connectors.clients.google_routes_client.GoogleRoutesClient",
            return_value=routes_client,
        ) as client_class,
    ):
        yield routes_client
    routes_client.built_with = client_class.call_args


async def _call(
    events: list[dict[str, Any]],
    *,
    settings: SimpleNamespace | None = None,
    redis: MagicMock | None = None,
    route: dict[str, Any] | Exception = HALF_AN_HOUR,
    user: SimpleNamespace | None = None,
) -> tuple[dict[str, Any] | None, MagicMock, MagicMock]:
    """Run the real advice with the cache, the home location and Routes replaced."""
    cache = redis if redis is not None else _redis()
    with _providers(cache, route) as routes_client:
        advice = await fetch_departure_advice(
            uuid4(), user or _user(), settings or _settings(), events
        )
    return advice, routes_client, cache


class TestWhenItIsSaid:
    async def test_far_from_the_time_to_leave_nothing_is_said_and_the_plan_is_kept(self) -> None:
        """An event in 2 h 30, half an hour away: two hours left before leaving."""
        advice, routes, cache = await _call([_event(150)])

        assert advice is None
        routes.compute_route.assert_awaited_once()
        kept = json.loads(cache.set.await_args.args[1])
        assert kept["eta_minutes"] == 30
        # Kept until the event starts: nothing asks Routes again meanwhile.
        assert cache.set.await_args.kwargs["ex"] == 150 * 60

    async def test_inside_the_window_it_says_how_long_is_left(self) -> None:
        advice, _, _ = await _call([_event(80)])

        assert advice is not None
        assert advice["minutes_until_leave"] == 50
        assert advice["eta_minutes"] == 30
        # The person's own clock: 12:00 in Tokyo now, the event at 13:20.
        assert (advice["leave_by_local"], advice["event_start_local"]) == ("12:50", "13:20")
        assert advice["destination"] == "10 Sample Street, Sampleville"
        assert "occupied_by" not in advice
        # The instant itself, for whoever bounds a push by it.
        assert datetime.fromisoformat(advice["event_start_at"]) == NOW + timedelta(minutes=80)

    @pytest.mark.parametrize(("starts_in", "said"), [(120, True), (121, False)])
    async def test_the_window_opens_one_cooldown_and_one_pass_before_the_time_to_leave(
        self, starts_in: int, said: bool
    ) -> None:
        """Two passes were one cooldown wide: a notification sent just before the
        window refused both, and the advice was never said (3.6 % to 10 % of the
        windows in a simulation of the real gates, 08/12). One pass more, and no
        single earlier notification can refuse every pass of the window."""
        advice, _, _ = await _call([_event(starts_in)])

        assert (advice is not None) is said

    @pytest.mark.parametrize(("starts_in", "said"), [(180, True), (181, False)])
    async def test_a_longer_cooldown_opens_the_window_earlier(
        self, starts_in: int, said: bool
    ) -> None:
        """Two hours of cooldown and a pass: the window opens 150 min before leaving."""
        advice, _, _ = await _call(
            [_event(starts_in)],
            settings=_settings(
                heartbeat_global_cooldown_hours=2, heartbeat_departure_lookahead_hours=4
            ),
        )

        assert (advice is not None) is said

    async def test_inside_the_window_an_old_plan_is_refreshed_before_it_is_said(self) -> None:
        """Said at the window's first pass, the travel time is the traffic of now."""
        advice, routes, _ = await _call(
            [_event(115)], redis=_redis(_plan(30, computed_minutes_ago=40))
        )

        routes.compute_route.assert_awaited_once()
        assert advice is not None and advice["minutes_until_leave"] == 85

    @pytest.mark.parametrize("starts_in", [30, 20])
    async def test_once_the_time_to_leave_has_come_nothing_is_said(self, starts_in: int) -> None:
        """« Leave by 12:00 » at 12:00, or ten minutes later, is no advice."""
        advice, _, _ = await _call([_event(starts_in)])

        assert advice is None


class TestThePlan:
    async def test_the_origin_reaches_routes_as_coordinates_never_as_an_address(self) -> None:
        """Measured 2026-12-08 on the real API: a « lat,lon » STRING is sent as an
        address waypoint, which Routes refuses (400 INVALID_ARGUMENT) — no advice
        could ever be computed. Read through the real client's own waypoint."""
        _, routes, _ = await _call([_event(80)])

        origin = routes.compute_route.await_args.kwargs["origin"]
        waypoint = GoogleRoutesClient.__new__(GoogleRoutesClient)._build_waypoint(origin)

        assert waypoint == {"location": {"latLng": {"latitude": 35.68, "longitude": 139.76}}}

    async def test_a_kept_plan_is_not_asked_again_while_it_is_too_early(self) -> None:
        advice, routes, _ = await _call([_event(150)], redis=_redis(_plan(30)))

        assert advice is None
        routes.compute_route.assert_not_awaited()

    async def test_inside_the_window_a_fresh_plan_is_not_asked_again(self) -> None:
        advice, routes, _ = await _call(
            [_event(80)], redis=_redis(_plan(30, computed_minutes_ago=5))
        )

        assert advice is not None and advice["minutes_until_leave"] == 50
        routes.compute_route.assert_not_awaited()

    async def test_inside_the_window_an_old_plan_takes_the_traffic_of_the_moment(self) -> None:
        """Planned at 30 minutes two hours ago; the road now takes 45."""
        advice, routes, cache = await _call(
            [_event(80)],
            redis=_redis(_plan(30, computed_minutes_ago=120)),
            route={"routes": [{"duration": "2700s"}]},
        )

        routes.compute_route.assert_awaited_once()
        assert advice is not None
        assert (advice["eta_minutes"], advice["minutes_until_leave"]) == (45, 35)
        assert json.loads(cache.set.await_args.args[1])["eta_minutes"] == 45

    async def test_an_advice_said_early_keeps_its_plan(self) -> None:
        """Said two hours ahead because a workshop fills the time: the traffic
        of this instant is not the traffic of the departure, and a call at
        every pass until then buys nothing."""
        workshop = _event(50, lasts=85, summary="Workshop", location=None)

        advice, routes, _ = await _call(
            [workshop, _event(170)], redis=_redis(_plan(30, computed_minutes_ago=40))
        )

        assert advice is not None and advice["minutes_until_leave"] == 140
        routes.compute_route.assert_not_awaited()

    async def test_traffic_that_makes_it_too_late_ends_the_advice(self) -> None:
        advice, _, _ = await _call(
            [_event(80)],
            redis=_redis(_plan(30, computed_minutes_ago=120)),
            route={"routes": [{"duration": "5400s"}]},
        )

        assert advice is None

    async def test_a_drive_is_asked_with_no_time(self) -> None:
        """The client reads ``arrival_time`` for TRANSIT alone: sent on a drive,
        it promised a traffic forecast the request never asked for."""
        _, routes, _ = await _call([_event(80)])

        asked = routes.compute_route.await_args.kwargs
        assert "arrival_time" not in asked and "departure_time" not in asked
        assert asked["destination"] == "10 Sample Street, Sampleville"

    async def test_a_record_of_another_shape_is_computed_again(self) -> None:
        """What the previous version cached is not a plan."""
        legacy = json.dumps({"event_title": "Client meeting", "eta_minutes": 25})

        advice, routes, _ = await _call([_event(80)], redis=_redis(legacy))

        routes.compute_route.assert_awaited_once()
        assert advice is not None and advice["eta_minutes"] == 30

    def test_the_key_is_the_same_on_every_worker(self) -> None:
        """No builtin ``hash()``: it is seeded per process, and a key that
        changes with the worker misses the plan and pays Routes again."""
        user_id = uuid4()
        event = _event(120)
        start = datetime.fromisoformat(event["start_raw"]["dateTime"])

        key = departure._departure_cache_key(user_id, event, start)

        digest = hashlib.sha1(
            f"{event['summary']}|{event['location']}|{start.isoformat()}".encode(),
            usedforsecurity=False,
        ).hexdigest()[:16]
        assert key == f"heartbeat:departure:{user_id}:{digest}"


class TestWhatIsNoAdvice:
    async def test_a_switched_off_source_asks_nothing(self) -> None:
        advice, routes, _ = await _call(
            [_event(80)], settings=_settings(heartbeat_departure_enabled=False)
        )

        assert advice is None
        routes.compute_route.assert_not_awaited()

    @pytest.mark.parametrize(
        "location",
        [None, "", "https://meet.example.com/abc-defg", "www.example.com/room/42"],
        ids=["none", "empty", "a video link", "a bare web address"],
    )
    async def test_an_event_that_names_no_place_asks_nothing(self, location: str | None) -> None:
        advice, routes, _ = await _call([_event(80, location=location)])

        assert advice is None
        routes.compute_route.assert_not_awaited()

    async def test_an_event_beyond_the_lookahead_asks_nothing(self) -> None:
        advice, routes, _ = await _call([_event(8 * 60)])

        assert advice is None
        routes.compute_route.assert_not_awaited()

    async def test_a_route_nobody_can_compute_is_kept_as_such(self) -> None:
        advice, _, cache = await _call([_event(80)], route={"routes": []})

        assert advice is None
        assert json.loads(cache.set.await_args.args[1])["eta_minutes"] is None

    async def test_and_is_not_asked_again(self) -> None:
        advice, routes, _ = await _call([_event(80)], redis=_redis(_plan(None)))

        assert advice is None
        routes.compute_route.assert_not_awaited()

    async def test_a_travel_time_as_long_as_the_lookahead_is_no_advice(self) -> None:
        """Three hours to a meeting room: an address the provider misread."""
        advice, _, cache = await _call([_event(170)], route={"routes": [{"duration": "10800s"}]})

        assert advice is None
        assert json.loads(cache.set.await_args.args[1])["eta_minutes"] is None

    async def test_a_provider_that_fails_is_asked_again_at_the_next_pass(self) -> None:
        advice, _, cache = await _call([_event(80)], route=RuntimeError("provider down"))

        assert advice is None
        cache.set.assert_not_awaited()

    async def test_no_home_location_is_a_silent_gate_not_a_warning(self) -> None:
        """No configured home is an expected state: no call, and no warning each pass."""
        from src.domains.users.user_location_service import NoLocationAvailableError

        service = MagicMock()
        service.get_effective_location_for_proactive = AsyncMock(
            side_effect=NoLocationAvailableError("no home")
        )
        routes_client = MagicMock()
        routes_client.compute_route = AsyncMock()
        routes_client.close = AsyncMock()
        cache = _redis()

        with (
            patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=cache)),
            patch(
                "src.domains.users.user_location_service.UserLocationService",
                return_value=service,
            ),
            patch(
                "src.domains.connectors.clients.google_routes_client.GoogleRoutesClient",
                return_value=routes_client,
            ),
            patch.object(departure, "logger") as log,
        ):
            advice = await fetch_departure_advice(uuid4(), _user(), _settings(), [_event(80)])

        assert advice is None
        routes_client.compute_route.assert_not_awaited()
        log.warning.assert_not_called()
        cache.set.assert_not_awaited()

    async def test_the_route_is_asked_in_the_instance_language_when_the_person_has_none(
        self,
    ) -> None:
        """A known person's empty language is the instance default, never the
        requester's and never a literal (ADR-323)."""
        with patch.object(config_settings, "default_language", "it"), language_scope("de"):
            advice, routes, _ = await _call([_event(80)], user=_user(language=None))

        assert advice is not None
        assert routes.built_with.kwargs == {"language": "it"}


class TestSomethingFillsTheTimeUntilLeaving:
    """Nobody can be told during a meeting the pass stands aside for.

    The time to TELL is the time to leave, or the start of whatever fills the
    calendar until then; the window opens two passes before THAT.
    """

    async def test_it_is_said_before_what_runs_until_the_time_to_leave(self) -> None:
        """Workshop 12:50 → 14:15, leaving at 14:20 for 14:50: tell before 12:50."""
        workshop = _event(50, lasts=85, summary="Workshop", location=None)

        advice, _, _ = await _call([workshop, _event(170)])

        assert advice is not None
        assert advice["minutes_until_leave"] == 140
        assert advice["occupied_by"] == "Workshop"

    async def test_a_free_pass_before_leaving_keeps_the_usual_window(self) -> None:
        """Workshop over at 13:45, leaving at 14:20: a pass runs in between."""
        workshop = _event(50, lasts=55, summary="Workshop", location=None)

        advice, _, _ = await _call([workshop, _event(170)])

        assert advice is None

    async def test_a_run_of_events_is_one_block(self) -> None:
        first = _event(20, lasts=60, summary="Standup", location=None)
        second = _event(80, lasts=58, summary="Workshop", location=None)

        advice, _, _ = await _call([first, second, _event(170)])

        assert advice is not None
        assert advice["occupied_by"] == "Standup"


class TestSaidOnce:
    """« Never resend it for the same event » was a sentence of the prompt and
    nothing else (ADR-284): the plan now remembers that it was told."""

    async def test_an_advice_already_told_is_not_shown_again(self) -> None:
        advice, routes, _ = await _call([_event(80)], redis=_redis(_plan(30, told=True)))

        assert advice is None
        routes.compute_route.assert_not_awaited()

    async def test_a_sent_notification_that_used_it_marks_the_plan(self) -> None:
        cache = _redis(_plan(30), seconds_left=4800)
        advice, _, _ = await _call([_event(80)], redis=cache)
        assert advice is not None

        with patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=cache)):
            await departure.note_departure_told(advice, [departure.SOURCE_LABEL])

        key, record = cache.set.await_args.args
        assert key == advice["plan_key"]
        assert json.loads(record) == {**json.loads(_plan(30)), "told": True}
        # For as long as the plan had left: the mark dies with the event.
        assert cache.set.await_args.kwargs["ex"] == 4800

    @pytest.mark.parametrize("sources", [[], ["CURRENT_WEATHER", "UPCOMING_CALENDAR_EVENTS"]])
    async def test_a_notification_about_something_else_marks_nothing(
        self, sources: list[str]
    ) -> None:
        cache = _redis(_plan(30))
        advice, _, _ = await _call([_event(80)], redis=cache)

        with patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=cache)):
            await departure.note_departure_told(advice, sources)

        cache.set.assert_not_awaited()

    async def test_a_cache_that_fails_never_costs_the_notification(self) -> None:
        with patch(
            "src.infrastructure.cache.redis.get_redis_cache",
            AsyncMock(side_effect=RuntimeError("cache down")),
        ):
            await departure.note_departure_told({"plan_key": "k"}, [departure.SOURCE_LABEL])

    def test_the_label_is_one_the_decision_can_write(self) -> None:
        """A label the schema does not know is repaired away: the mark would never be set."""
        decision = HeartbeatDecision(
            action="notify",
            reason="time to leave",
            message_draft="Leave by 12:50.",
            sources_used=[departure.SOURCE_LABEL],
        )

        assert decision.sources_used == [departure.SOURCE_LABEL]

    async def test_the_task_hands_what_was_sent_to_the_mark(self) -> None:
        """The hook that knows a notification left is the one that marks."""
        from contextlib import asynccontextmanager

        from src.domains.heartbeat import proactive_task
        from src.domains.heartbeat.schemas import HeartbeatTarget
        from src.infrastructure.proactive.base import ContentSource, ProactiveTaskResult

        advice = {"plan_key": "heartbeat:departure:x:y"}
        target = HeartbeatTarget(
            context=HeartbeatContext(departure_advice=advice),
            decision=HeartbeatDecision(
                action="notify",
                reason="time to leave",
                message_draft="Leave by 12:50.",
                sources_used=[departure.SOURCE_LABEL],
            ),
        )
        result = ProactiveTaskResult(
            success=True,
            content="Leave by 12:50.",
            source=ContentSource.HEARTBEAT,
            target_id=str(uuid4()),
            metadata={"sources_used": [departure.SOURCE_LABEL]},
        )

        @asynccontextmanager
        async def _db() -> Any:
            session = MagicMock()
            session.commit = AsyncMock()
            yield session

        with (
            patch.object(proactive_task, "get_db_context", _db),
            patch.object(proactive_task, "settle_sms_notification", AsyncMock()),
            patch.object(proactive_task, "store_heartbeat_continuity", AsyncMock()),
            patch("src.domains.heartbeat.repository.HeartbeatNotificationRepository") as repository,
            patch.object(proactive_task, "note_departure_told", AsyncMock()) as mark,
        ):
            repository.return_value.create = AsyncMock()
            await proactive_task.HeartbeatProactiveTask().on_notification_sent(
                uuid4(), target, result
            )

        mark.assert_awaited_once_with(advice, [departure.SOURCE_LABEL])


class TestWhatTheDecisionReads:
    def _rendered(self, **extra: Any) -> str:
        return HeartbeatContext(
            departure_advice={
                "event_title": "Client meeting",
                "event_start_local": "13:20",
                "eta_minutes": 30,
                "leave_by_local": "12:50",
                "minutes_until_leave": 50,
                "destination": "10 Sample Street, Sampleville",
                **extra,
            }
        ).to_prompt_context()

    def test_the_time_to_leave_and_how_long_is_left(self) -> None:
        rendered = self._rendered()

        assert "DEPARTURE ADVICE" in rendered
        assert "leave by 12:50" in rendered and "in 50 min" in rendered

    def test_what_fills_the_time_until_then_is_named(self) -> None:
        assert "Workshop" in self._rendered(occupied_by="Workshop")
        assert "until then" not in self._rendered()


class TestDueWhileTheyWrite:
    """``departure_due``: the one question asked while the person writes to LIA.

    It reads the calendar where the pass reads it and answers whether an advice
    is inside its window and not yet told; what it opened is filed in the
    register like the pass's own reads, and only behind the same gates.
    """

    async def _due(
        self,
        events: list[dict[str, Any]] | Exception,
        *,
        user: SimpleNamespace | None = None,
        settings: SimpleNamespace | None = None,
        redis: MagicMock | None = None,
        advice_error: Exception | None = None,
    ) -> tuple[bool, list[dict[str, Any]], AsyncMock]:
        filed: list[dict[str, Any]] = []
        read = AsyncMock(
            side_effect=events if isinstance(events, Exception) else None,
            return_value=None if isinstance(events, Exception) else events,
        )
        advice = (
            patch.object(departure, "fetch_departure_advice", AsyncMock(side_effect=advice_error))
            if advice_error is not None
            else nullcontext()
        )
        with (
            _providers(redis if redis is not None else _redis()),
            patch.object(departure, "read_calendar_events", read),
            patch.object(departure, "record_source_consultations", lambda **kw: filed.append(kw)),
            advice,
        ):
            due = await departure.departure_due(uuid4(), user or _user(), settings or _settings())
        return due, filed, read

    async def test_an_advice_inside_its_window_is_due(self) -> None:
        due, filed, _ = await self._due([_event(80)])

        assert due is True
        assert [(row["opened"], row["failed"]) for row in filed] == [
            (["calendar", "departure"], [])
        ]

    async def test_an_advice_whose_window_has_not_opened_is_not_due(self) -> None:
        due, filed, _ = await self._due([_event(150)])

        assert due is False
        assert [row["opened"] for row in filed] == [["calendar", "departure"]]

    async def test_an_advice_already_told_is_not_due(self) -> None:
        due, _, _ = await self._due([_event(80)], redis=_redis(_plan(30, told=True)))

        assert due is False

    @pytest.mark.parametrize(
        ("user", "settings"),
        [
            (_user(heartbeat_disabled_sources=["departure"]), _settings()),
            (_user(heartbeat_disabled_sources=["calendar"]), _settings()),
            (_user(), _settings(heartbeat_departure_enabled=False)),
        ],
        ids=["departure refused", "calendar refused", "departure off on the deployment"],
    )
    async def test_behind_a_closed_gate_nothing_is_read_or_filed(
        self, user: SimpleNamespace, settings: SimpleNamespace
    ) -> None:
        due, filed, read = await self._due([_event(80)], user=user, settings=settings)

        assert due is False
        read.assert_not_awaited()
        assert filed == []

    async def test_an_unreadable_calendar_is_filed_as_failed_and_admits_nothing(self) -> None:
        due, filed, _ = await self._due(RuntimeError("provider down"))

        assert due is False
        assert [(row["opened"], row["failed"]) for row in filed] == [(["calendar"], ["calendar"])]

    async def test_an_advice_that_could_not_be_computed_is_filed_as_failed(self) -> None:
        due, filed, _ = await self._due([_event(80)], advice_error=RuntimeError("cache down"))

        assert due is False
        assert [(row["opened"], row["failed"]) for row in filed] == [
            (["calendar", "departure"], ["departure"])
        ]

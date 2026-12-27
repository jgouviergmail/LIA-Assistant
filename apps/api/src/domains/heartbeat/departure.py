"""Departure advice: a travel time kept as a plan, said while it can be acted on (P6).

A second-pass source: it reads the calendar events the first pass fetched, asks
the Routes API how long the way to the next located one takes, and places a
« leave by » in front of the decision.

What the first version got wrong, measured 2026-12-08:

- the advice was shown from the moment the event entered the lookahead — up to
  150 minutes before the time to leave — and stayed shown after that time had
  passed, under a prompt rule calling it time-critical;
- ``arrival_time`` was handed to a DRIVE request, which the client reads for
  TRANSIT alone, so the travel time was the traffic of the instant, hours early;
- any location was sent as a destination, a video link included, and a route
  nobody could compute was asked again at every pass;
- « never resend it for the same event » was a sentence of the prompt, held by
  nothing (ADR-284).

Three notions replace it:

- a **plan** — the travel time — is computed once when the event enters the
  lookahead and kept until the event starts. It is refreshed with the traffic of
  the moment once the window is open, never more often than the freshness the
  setting states. « No route » is a plan too: kept, not asked again.
- a **window** — the advice is shown from one global cooldown and one pass
  before the time to TELL until the time to leave. The time to tell is the time
  to leave, or the start of whatever fills the person's calendar until then:
  nobody can be told during a meeting the pass stands aside for. Two passes were
  ONE cooldown wide (measured 2026-12-08): a notification sent just before the
  window refused both, and the advice was never said in 3.6 % to 10 % of the
  windows of a simulation of the real gates — 0.1 % to 0.4 % one pass wider.
- **said once** — a notification that used the advice marks the plan, and a
  marked plan shows nothing more.
- **said even mid-conversation** — the advice alone passes the activity cooldown
  (owner decision 2026-12-08): while the person writes to LIA, the runner asks
  :func:`departure_due`, and the pass it admits may tell the advice and nothing
  else (``infrastructure/proactive/admission``).

At most ONE Routes call per pass. Every gate and every failure is a silent
None: a bonus source never costs the decision.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, tzinfo
from time import perf_counter
from typing import Any, Final
from uuid import UUID

import structlog

from src.core.i18n import normalize_language
from src.core.time_utils import resolve_user_timezone
from src.domains.heartbeat.calendar_context import read_calendar_events
from src.domains.heartbeat.consultations import record_source_consultations
from src.domains.heartbeat.event_times import event_start
from src.domains.heartbeat.source_policy import is_source_available, is_source_enabled

logger = structlog.get_logger(__name__)

#: The label a decision cites when its notification rests on this advice
#: (``HeartbeatSourceLabel``).
SOURCE_LABEL: Final = "DEPARTURE_ADVICE"

#: The fewest passes the window holds, whatever the cooldown: one refused pass
#: still leaves another.
_MIN_PASSES_AHEAD: Final = 2

#: What a location that is a link starts with or contains: a call, not a place.
_LINK_MARKS: Final = ("://", "www.")

#: The advice's own field naming its plan — never rendered, read back by the mark.
_PLAN_KEY: Final = "plan_key"

#: The sources ``departure_due`` opens, in order: the advice reads the calendar.
_READS_WHEN_DUE: Final = ("calendar", "departure")


@dataclass(frozen=True, slots=True)
class _Plan:
    """How long the way takes, when that was asked, and whether it was told.

    Attributes:
        eta_minutes: The travel time, or None when no usable route exists — a
            fact about this event, kept so that it is not asked again.
        computed_at: When Routes answered.
        told: A notification that used the advice has left.
    """

    eta_minutes: int | None
    computed_at: datetime
    told: bool = False

    def record(self) -> str:
        """The plan as the cache keeps it."""
        return json.dumps(
            {
                "eta_minutes": self.eta_minutes,
                "computed_at": self.computed_at.isoformat(),
                "told": self.told,
            }
        )


@dataclass(frozen=True, slots=True)
class _Trip:
    """The event the person is going to, and what the pass knows around it.

    Attributes:
        target: The event.
        start: When it starts.
        key: Where its plan is kept.
        calendar_events: Every event of the pass.
        user_tz: The person's zone.
        tick: The period passes run at.
        lead: How long before the time to tell the window opens.
    """

    target: dict[str, Any]
    start: datetime
    key: str
    calendar_events: list[dict[str, Any]]
    user_tz: tzinfo
    tick: timedelta
    lead: timedelta

    def leave_by(self, plan: _Plan) -> datetime:
        """The time to leave under a plan that has a travel time."""
        return self.start - timedelta(minutes=plan.eta_minutes or 0)


def _departure_cache_key(user_id: UUID, target: dict[str, Any], start: datetime) -> str:
    """Deterministic Redis key for the per-(user, event) plan.

    Built on a sha1 digest of the event identity triple — NEVER the builtin
    ``hash()``, whose string hashing is randomized per process
    (PYTHONHASHSEED): a randomized key would miss the plan on every other
    worker/restart and defeat the paid-Routes budget.
    """
    digest = hashlib.sha1(
        f"{target.get('summary')}|{target.get('location')}|{start.isoformat()}".encode(),
        usedforsecurity=False,
    ).hexdigest()[:16]
    return f"heartbeat:departure:{user_id}:{digest}"


def _is_place(location: Any) -> bool:
    """Whether an event's location can be travelled to: a link is a call."""
    text = str(location or "").strip().lower()
    return bool(text) and not any(mark in text for mark in _LINK_MARKS)


def _pick_departure_target(
    calendar_events: list[dict[str, Any]],
    user_tz: tzinfo,
    now: datetime,
    lookahead: timedelta,
) -> tuple[dict[str, Any], datetime] | None:
    """First event with a place to go to, starting inside the lookahead."""
    for event in calendar_events:
        if not _is_place(event.get("location")):
            continue
        start = event_start(event.get("start_raw"), user_tz)
        if start is None or start <= now or start > now + lookahead:
            continue
        return event, start
    return None


def _tell_by(leave_by: datetime, trip: _Trip) -> tuple[datetime, str | None]:
    """The latest instant the person can still be told, and what fills the rest.

    An event that leaves less than one pass of free time before the instant
    moves it to its own start; a run of such events is one block. The event the
    person is going to starts after the time to leave, so it never counts.

    Args:
        leave_by: The time to leave.
        trip: The trip, with the events of the pass.

    Returns:
        The instant, and the title of what the person is in from then on —
        None when nothing fills the time before leaving.
    """
    spans = []
    for event in trip.calendar_events:
        start = event_start(event.get("start_raw"), trip.user_tz)
        end = event_start(event.get("end_raw"), trip.user_tz)
        if start is not None and end is not None:
            spans.append((start, end, str(event.get("summary") or "")))

    tell_by, occupied_by = leave_by, None
    for start, end, title in sorted(spans, key=lambda span: span[0], reverse=True):
        if start < tell_by and end > tell_by - trip.tick:
            tell_by, occupied_by = start, title
    return tell_by, occupied_by


async def _cache() -> Any | None:
    """The cache, or None when it cannot be reached: the plan is then computed."""
    try:
        from src.infrastructure.cache.redis import get_redis_cache

        return await get_redis_cache()
    except Exception as e:  # noqa: BLE001 — a cache is never the answer
        logger.debug("heartbeat_departure_cache_unavailable", error_type=type(e).__name__)
        return None


async def _read_plan(redis: Any | None, key: str) -> _Plan | None:
    """The kept plan, or None when there is none that reads as one."""
    if redis is None:
        return None
    try:
        raw = await redis.get(key)
        record = json.loads(raw) if raw is not None else None
        if not isinstance(record, dict) or "computed_at" not in record:
            return None
        eta = record.get("eta_minutes")
        return _Plan(
            eta_minutes=eta if isinstance(eta, int) else None,
            computed_at=datetime.fromisoformat(str(record["computed_at"])),
            told=record.get("told") is True,
        )
    except Exception as e:  # noqa: BLE001 — an unreadable record is no plan
        logger.debug("heartbeat_departure_cache_read_failed", error_type=type(e).__name__)
        return None


async def _keep_plan(redis: Any | None, key: str, plan: _Plan, *, seconds: float) -> None:
    """Keep the plan for a number of seconds, best-effort."""
    if redis is None:
        return
    try:
        await redis.set(key, plan.record(), ex=max(60, int(seconds)))
    except Exception as e:  # noqa: BLE001 — a cache is never the answer
        logger.debug("heartbeat_departure_cache_write_failed", error_type=type(e).__name__)


async def _travel_minutes(user: Any, destination: str, language: str) -> int | None:
    """Ask Routes how long the way takes now, by car.

    No time is sent: the client reads ``arrival_time`` for TRANSIT alone, and
    the traffic of the moment is the departure's once leaving is near. The
    origin travels as coordinates, like every other caller's: written as a
    « lat,lon » string it was sent as an ADDRESS, which Routes refuses (400,
    measured 2026-12-08) — no advice had ever been computed that way.

    Returns:
        The travel time in minutes, or None when Routes names no route.

    Raises:
        NoLocationAvailableError: The person has no home location.
        Exception: Whatever the provider raised.
    """
    from src.domains.connectors.clients.google_routes_client import GoogleRoutesClient
    from src.domains.users.user_location_service import UserLocationService
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        effective = await UserLocationService(db).get_effective_location_for_proactive(user)

    client = GoogleRoutesClient(language=language)
    try:
        route = await client.compute_route(
            origin={"lat": effective.lat, "lon": effective.lon}, destination=destination
        )
    finally:
        await client.close()

    routes = route.get("routes") or []
    duration = str((routes[0] if routes else {}).get("duration", ""))
    if not duration.endswith("s"):
        return None
    try:
        return max(1, int(float(duration.rstrip("s"))) // 60)
    except ValueError:
        return None


async def _plan_route(
    user_id: UUID, user: Any, destination: str, lookahead: timedelta, now: datetime
) -> _Plan | None:
    """Compute a plan, or None when the question may be asked again later.

    Returns:
        A plan — with no travel time when Routes names no route, or one so long
        that the event entered the lookahead after the time to leave (an
        address the provider misread reads the same). None when nothing was
        learned: no home location, or the provider failed.
    """
    from src.domains.users.user_location_service import NoLocationAvailableError

    language = normalize_language(getattr(user, "language", None))
    try:
        eta = await _travel_minutes(user, destination, language)
    except NoLocationAvailableError:
        # Expected, not a failure: no home location means no origin. Silent,
        # every pass, and nothing kept — the person may state one any time.
        logger.debug("heartbeat_departure_no_location", user_id=str(user_id))
        return None
    except Exception as e:  # noqa: BLE001 — a bonus source never costs the decision
        logger.warning(
            "heartbeat_departure_failed", user_id=str(user_id), error_type=type(e).__name__
        )
        return None
    if eta is not None and timedelta(minutes=eta) >= lookahead:
        eta = None
    return _Plan(eta_minutes=eta, computed_at=now)


def _advice(plan: _Plan, trip: _Trip, now: datetime) -> dict[str, Any] | None:
    """The advice a plan gives right now, or None outside its window."""
    if plan.eta_minutes is None:
        return None
    leave_by = trip.leave_by(plan)
    tell_by, occupied_by = _tell_by(leave_by, trip)
    if not tell_by - trip.lead <= now < leave_by:
        return None
    advice: dict[str, Any] = {
        "event_title": trip.target.get("summary", "Untitled"),
        "event_start_local": trip.start.astimezone(trip.user_tz).strftime("%H:%M"),
        # The instant itself: a push about this advice does not outlive it.
        "event_start_at": trip.start.astimezone(UTC).isoformat(),
        "eta_minutes": plan.eta_minutes,
        "leave_by_local": leave_by.astimezone(trip.user_tz).strftime("%H:%M"),
        "minutes_until_leave": max(1, int((leave_by - now).total_seconds() // 60)),
        "destination": str(trip.target["location"]),
        _PLAN_KEY: trip.key,
    }
    if occupied_by:
        advice["occupied_by"] = occupied_by
    return advice


def _calls_for_fresh_traffic(plan: _Plan, trip: _Trip, now: datetime, freshness: timedelta) -> bool:
    """Whether an old plan is worth a new call: only once the window is open.

    An advice said hours ahead — something fills the time until leaving — keeps
    its plan: the traffic of that instant is not the departure's, and a call at
    every pass until then would buy nothing.
    """
    return now - plan.computed_at > freshness and now >= trip.leave_by(plan) - trip.lead


async def fetch_departure_advice(
    user_id: UUID,
    user: Any,
    settings: Any,
    calendar_events: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """Leave-by advice for the next event with a place to go to, inside its window.

    Args:
        user_id: Whose pass.
        user: The account row (zone, language, home location).
        settings: The application settings.
        calendar_events: What the first pass fetched; ``start_raw`` and
            ``end_raw`` carry the provider's own instants. The days ahead the work
            reads (``ahead``) are no trip of this pass, nor what fills it.

    Returns:
        ``{event_title, event_start_local, event_start_at, eta_minutes,
        leave_by_local, minutes_until_leave, destination, plan_key}``, plus
        ``occupied_by`` when something fills the time until leaving — or None.
    """
    calendar_events = [e for e in calendar_events or () if not e.get("ahead")]
    if not getattr(settings, "heartbeat_departure_enabled", False) or not calendar_events:
        return None

    user_tz = resolve_user_timezone(user)
    now = datetime.now(UTC)
    lookahead = timedelta(hours=settings.heartbeat_departure_lookahead_hours)
    picked = _pick_departure_target(calendar_events, user_tz, now, lookahead)
    if picked is None:
        return None
    target, start = picked
    tick = timedelta(minutes=settings.heartbeat_notification_interval_minutes)
    trip = _Trip(
        target=target,
        start=start,
        key=_departure_cache_key(user_id, target, start),
        calendar_events=calendar_events,
        user_tz=user_tz,
        tick=tick,
        # One cooldown and one pass: no single earlier notification can refuse
        # every pass of the window.
        lead=max(
            _MIN_PASSES_AHEAD * tick,
            timedelta(hours=settings.heartbeat_global_cooldown_hours) + tick,
        ),
    )
    destination = str(target["location"])
    until_start = (start - now).total_seconds()

    redis = await _cache()
    plan = await _read_plan(redis, trip.key)
    if plan is None:
        plan = await _plan_route(user_id, user, destination, lookahead, now)
        if plan is None:
            return None
        await _keep_plan(redis, trip.key, plan, seconds=until_start)
    if plan.told:
        return None

    advice = _advice(plan, trip, now)
    freshness = timedelta(seconds=settings.heartbeat_departure_cache_ttl_seconds)
    if advice is None or not _calls_for_fresh_traffic(plan, trip, now, freshness):
        return advice

    # Leaving is near and the plan was made earlier: the traffic of the moment.
    refreshed = await _plan_route(user_id, user, destination, lookahead, now)
    if refreshed is None:
        return advice
    await _keep_plan(redis, trip.key, refreshed, seconds=until_start)
    return _advice(refreshed, trip, now)


async def departure_due(user_id: UUID, user: Any, settings: Any) -> bool:
    """Whether an advice is due now: the one thing allowed past the activity cooldown.

    Asked by the runner when the person is writing to LIA (owner decision
    2026-12-08: a long conversation swallowed 27 to 29 % of the advices at four
    messages an hour). The calendar is read where the pass reads it
    (``calendar_context``), so the pass this admits finds the same advice, and
    what was opened is filed like the pass's own reads, behind the same gates.

    Args:
        user_id: Whose pass.
        user: The account row.
        settings: The application settings.

    Returns:
        True when an advice is inside its window and not yet told. False when the
        departure or the calendar is refused or not run here, when nothing is
        due, or when a source could not be read — the activity cooldown then
        stands, and the failure is filed in the register.
    """
    if not all(
        is_source_enabled(user, name) and is_source_available(settings, name)
        for name in _READS_WHEN_DUE
    ):
        return False
    opened: list[str] = []
    failed: list[str] = []
    advice: dict[str, Any] | None = None
    started = perf_counter()
    try:
        opened.append("calendar")
        events = await read_calendar_events(user_id, user, settings)
        opened.append("departure")
        advice = await fetch_departure_advice(user_id, user, settings, events)
    except Exception as e:  # noqa: BLE001 - unreadable is said, and admits nothing
        failed.append(opened[-1])
        logger.warning(
            "heartbeat_departure_due_unreadable",
            user_id=str(user_id),
            source=opened[-1],
            error_type=type(e).__name__,
        )
    record_source_consultations(
        user_id=user_id,
        opened=opened,
        failed=failed,
        duration_ms=int((perf_counter() - started) * 1000),
    )
    return advice is not None


async def note_departure_told(advice: dict[str, Any] | None, sources_used: list[str]) -> None:
    """Remember that an advice was told, so that its plan shows nothing more.

    Called once a notification has LEFT, with what it rested on: an advice the
    decision saw and did not use stays available to the next pass. Never raises
    — the notification has already gone out.

    Args:
        advice: The advice the decision was shown, or None.
        sources_used: The labels the sent notification cites.
    """
    key = (advice or {}).get(_PLAN_KEY)
    if not key or SOURCE_LABEL not in sources_used:
        return
    redis = await _cache()
    plan = await _read_plan(redis, str(key))
    if redis is None or plan is None:
        return
    try:
        left = await redis.ttl(str(key))
    except Exception as e:  # noqa: BLE001 — a cache is never the answer
        logger.debug("heartbeat_departure_cache_read_failed", error_type=type(e).__name__)
        return
    if isinstance(left, int) and left > 0:
        # For as long as the plan had left: the mark dies with the event.
        await _keep_plan(redis, str(key), replace(plan, told=True), seconds=left)


__all__ = ["SOURCE_LABEL", "fetch_departure_advice", "note_departure_told"]

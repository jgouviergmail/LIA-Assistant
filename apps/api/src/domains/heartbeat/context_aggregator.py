"""
Heartbeat Context Aggregator.

Fetches context from multiple sources in parallel (asyncio.gather) for
the LLM decision phase. Each source is independently failable — a single
source failure does not block other sources.

Sources:
- Calendar: upcoming events (Google Calendar, Apple Calendar, or Microsoft — dynamic resolution)
- Tasks: pending/overdue tasks (Google Tasks or Microsoft To Do — dynamic resolution)
- Emails: today's unread inbox emails (Gmail, Apple Email, or Microsoft Outlook — dynamic resolution)
- Weather: current conditions + change detection (rain, temp, wind)
- Interests: trending user interest topics
- Memories: relevant entries from LangGraph Store
- Activity: last user interaction timestamp
- Recent heartbeats: anti-redundancy within heartbeat type
- Recent interest notifications: cross-type dedup
- Time: local time context (always available)
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.constants import (
    CALENDAR_WINDOW_READ_MAX,
    HEARTBEAT_CONTENT_EXCERPT_CHARS,
    HEARTBEAT_CONTEXT_CALENDAR_EVENTS_MAX,
)
from src.domains.connectors.clients.calendar_lists import read_owned_events
from src.domains.connectors.clients.event_order import soonest_first
from src.domains.connectors.companion_weather import publish_companion_weather
from src.domains.connectors.service import ConnectorService
from src.domains.conversations.activity_probe import fetch_last_seen_at
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled

#: Fetched by ``_second_pass`` rather than the parallel gather, and read
#: just the same.
from src.domains.heartbeat.consultations import record_source_consultations
from src.domains.heartbeat.context_sources import (
    detect_weather_changes,
    fetch_birthdays_context,
    fetch_departure_advice,
    fetch_focus_context,
    fetch_open_loops_context,
    fetch_recent_other_notifications,
    fetch_theatre_context,
    fetch_workboard_context,
)
from src.domains.heartbeat.context_sources import (
    format_utc_datetime as _format_utc_datetime,
)
from src.domains.heartbeat.context_sources import (
    resolve_user_tz as _resolve_user_tz,
)
from src.domains.heartbeat.habit_context import fetch_habits_context
from src.domains.heartbeat.health_context import fetch_health_signals
from src.domains.heartbeat.mail_context import unread_mail_summaries
from src.domains.heartbeat.repository import HeartbeatNotificationRepository
from src.domains.heartbeat.schemas import HeartbeatContext, WeatherChange
from src.domains.heartbeat.second_pass_query import build_second_pass_query
from src.domains.heartbeat.sms_context import fetch_sms_context
from src.domains.heartbeat.source_placement import SOURCE_PLACEMENTS
from src.domains.heartbeat.source_policy import is_source_available, is_source_enabled
from src.domains.heartbeat.tasks_context import fetch_tasks_context
from src.domains.interests.models import InterestNotification, UserInterest
from src.domains.push_channels.wake import WakePayload
from src.domains.shared.consultation_surfaces import SourceNotOpened
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def _journals_enabled(user: Any) -> bool:
    """A refused journal is neither searched nor filed as consulted."""
    return bool(
        getattr(user, "journals_enabled", False)
        and get_settings().journals_enabled
        and await is_capability_enabled(PlatformCapability.JOURNALS)
    )


def _format_event_time(dt_field: dict[str, Any] | None, user_tz: ZoneInfo) -> str:
    """Convert a calendar event start/end dict to a human-readable local time.

    Handles all three providers:
    - Google:    {"dateTime": "2026-03-15T14:00:00+01:00"}  (offset in string)
    - Microsoft: {"dateTime": "2026-03-15T10:00:00", "timeZone": "Europe/Paris"}
    - Apple:     {"dateTime": "2026-03-15T15:00:00"}  (CalDAV: may be naive)
    - All-day:   {"date": "2026-03-15"}

    Naive datetimes (no offset, no timeZone field) are assumed to be in the
    user's local timezone, which is the correct default for CalDAV servers that
    return local times without TZID.

    Returns a compact string in the user's timezone:
    - Today's events: '15:00'
    - Other days: '2026-03-16 09:00'
    - All-day: '2026-03-15 (all day)'
    - Missing data: '?'
    """
    if not dt_field:
        return "?"

    # All-day event
    date_str = dt_field.get("date")
    if date_str and not dt_field.get("dateTime"):
        return f"{date_str} (all day)"

    raw = dt_field.get("dateTime")
    if not raw:
        return "?"

    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))

        # Naive datetime: use explicit timeZone field (Microsoft) or user tz (CalDAV)
        if dt.tzinfo is None:
            event_tz_str = dt_field.get("timeZone")
            if event_tz_str:
                try:
                    event_tz = ZoneInfo(event_tz_str)
                except KeyError, ValueError:
                    event_tz = user_tz
            else:
                event_tz = user_tz
            dt = dt.replace(tzinfo=event_tz)

        local_dt = dt.astimezone(user_tz)
        now_local = datetime.now(user_tz)
        # Include date when the event is not today
        if local_dt.date() != now_local.date():
            return local_dt.strftime("%Y-%m-%d %H:%M")
        return local_dt.strftime("%H:%M")
    except ValueError, TypeError:
        return str(raw)


class ContextAggregator:
    """Aggregates context from multiple sources for heartbeat LLM decision.

    Each source fetch is independent and failable. Sources are fetched
    in parallel via asyncio.gather(return_exceptions=True).

    CRITICAL — DB SESSIONS: SQLAlchemy AsyncSession does NOT allow concurrent
    operations on a single session. Every fetcher gathered in ``aggregate()``
    therefore runs with its OWN session (``_with_fresh_session`` /
    ``get_db_context()``, same pattern as ``briefing/fetchers.py``); sharing
    ``self._db`` across the gather lost sources non-deterministically
    (audit N-209). ``self._db`` remains ONLY for the sequential second pass
    (``_fetch_journals``) that runs after the gather completes;
    ``_fetch_memories`` also runs in that second pass but manages its own
    scoped session internally.
    """

    def __init__(self, db: AsyncSession, wake: WakePayload | None = None) -> None:
        self._db = db
        self._wake = wake  # ADR-261: what the push sweep already fetched

    async def _with_fresh_session(
        self,
        fetch: Callable[..., Awaitable[Any]],
        *args: Any,
    ) -> Any:
        """Run one gathered fetcher with a dedicated DB session.

        Args:
            fetch: Fetcher coroutine function taking the session first.
            *args: Remaining fetcher arguments.

        Returns:
            Whatever the fetcher returns.
        """
        async with get_db_context() as db:
            return await fetch(db, *args)

    async def aggregate(
        self,
        user_id: UUID,
        user: Any,
    ) -> HeartbeatContext:
        """Fetch all context sources in parallel and build HeartbeatContext.

        Args:
            user_id: User UUID.
            user: User ORM model (for timezone, home_location, etc.).

        Returns:
            HeartbeatContext with all available data.
        """
        settings = get_settings()
        context = HeartbeatContext()

        # Always compute time context (no I/O, cannot fail)
        self._compute_time_context(context, user)

        # Parallel fetch of all I/O-bound sources — one DB session PER fetcher
        # (see class docstring); fetch_health_signals manages its own scoped
        # session internally. Memories are NOT fetched here: like journals,
        # they run in the second pass with a dynamic query (P8, ADR-135
        # symmetry — the historical static query anchored the same memories
        # cycle after cycle).
        #
        # Refused sources are skipped BEFORE their coroutine is built: a
        # coroutine created and never awaited leaks and warns, and skipping at
        # fetch time is also what makes a silenced source stop costing an API
        # call. The names NOT in the registry (activity, the anti-redundancy
        # windows) are never gated — they say what was already sent.
        # `scoped=True` means the fetcher expects a DB session as its first
        # argument (`_with_fresh_session` provides one); the others manage
        # their own — the connector fetchers open through the shared door, which
        # holds no session while the provider answers (ADR-304).
        common = (user_id, user, settings)
        specs: tuple[tuple[str, Any, tuple[Any, ...], bool], ...] = (
            ("calendar", self._fetch_calendar, common, False),
            ("tasks", fetch_tasks_context, common, False),
            ("emails", self._fetch_emails, common, False),
            ("weather", self._fetch_weather_with_changes, common, True),
            ("interests", self._fetch_interests, (user_id,), True),
            ("activity", self._fetch_activity, (user_id,), True),
            ("recent_heartbeats", self._fetch_recent_heartbeats, (user_id, user), True),
            ("recent_interests", self._fetch_recent_interest_notifications, (user_id, user), True),
            ("recent_other", self._fetch_recent_other_notifications, (user_id, user), True),
            ("health_signals", fetch_health_signals, common, False),
            ("sms", fetch_sms_context, common, False),
            ("birthdays", self._fetch_birthdays, common, False),
            ("open_loops", fetch_open_loops_context, common, True),
            ("habits", fetch_habits_context, (user_id, user, settings), True),
            ("workboard", fetch_workboard_context, common, True),
            # Each reader opens its own short session (``private_sessions``).
            ("focus", fetch_focus_context, common, False),
            ("theatre", fetch_theatre_context, common, False),
        )
        planned = [
            (name, self._with_fresh_session(fetch, *args) if scoped else fetch(*args))
            for name, fetch, args, scoped in specs
            # BOTH gates: the person's refusal, and whether this
            # deployment runs the subsystem at all. A source failing the
            # second opens nothing, so it must not be recorded as read.
            if is_source_enabled(user, name) and is_source_available(settings, name)
        ]
        started = perf_counter()
        results = await asyncio.gather(*(coro for _, coro in planned), return_exceptions=True)
        first_pass_opened = self._settle_first_pass(
            context, [name for name, _ in planned], results, user_id
        )

        # Second pass: fetch journals AND memories with a dynamic query built
        # from the aggregated context (calendar summary, weather, interests).
        # This ensures both are selected based on the actual notification
        # context, not a static generic query. Sequential on purpose — two
        # indexed queries, each on its own session (CLAUDE.md concurrency
        # guidance: a plain sequential pass is fine and simpler here).
        second_pass_opened = await self._second_pass(context, user_id, user, settings)

        # Everything above opened one of the person's sources, on LIA's own
        # initiative and while nobody was watching. Recorded here, at the one
        # place that knows what was PLANNED (a silenced source never was) and
        # what refused.
        record_source_consultations(
            user_id=user_id,
            # What the GATES let through, never the declaration: appending
            # ``SECOND_PASS_SOURCES`` wholesale recorded a journal read for
            # people who had switched their journals off.
            opened=first_pass_opened + second_pass_opened,
            failed=context.failed_sources,
            duration_ms=int((perf_counter() - started) * 1000),
        )
        return context

    def _settle_first_pass(
        self,
        context: HeartbeatContext,
        names: list[str],
        results: list[Any],
        user_id: UUID,
    ) -> list[str]:
        """Apply what each planned fetch answered, and say which sources were opened.

        A fetch that raised is a failed source; one whose reader found its own gate
        closed (``SourceNotOpened`` — a capability the operator switched off, asked at
        call time) opened nothing and is left out of the register, exactly like a
        source the deployment flag skipped before its coroutine was built.

        Args:
            context: The context being built; receives results and failed sources.
            names: The planned source names, in gather order.
            results: What each fetch returned, or the exception it raised.
            user_id: Whose sweep, for the failure log.

        Returns:
            The planned sources that were actually opened.
        """
        opened: list[str] = []
        for name, result in zip(names, results, strict=True):
            if isinstance(result, SourceNotOpened):
                continue
            opened.append(name)
            if isinstance(result, BaseException):
                logger.warning(
                    "heartbeat_source_failed",
                    source=name,
                    error=str(result),
                    user_id=str(user_id),
                )
                context.failed_sources.append(name)
            elif result is not None:
                self._apply_source_result(context, name, result)
        return opened

    async def _second_pass(
        self,
        context: HeartbeatContext,
        user_id: UUID,
        user: Any,
        settings: Any,
    ) -> list[str]:
        """Sources selected from the aggregated context, not from a static query.

        Journals and memories are searched with a query built from what the
        first pass found (P8, ADR-135); departure advice reads the person's
        home location and asks the Routes API for the next located event.
        Extracted from ``aggregate`` so the per-source gating (ADR-197) does
        not push it over the complexity ratchet.

        Returns:
            The sources this pass actually attempted — the gates are the only
            authority on that, and the register reads this rather than the
            declaration.
        """
        second_pass_query = build_second_pass_query(context)
        opened: list[str] = []

        if is_source_enabled(user, "journals") and await _journals_enabled(user):
            opened.append("journals")
            try:
                journal_result = await self._fetch_journals(user_id, user, query=second_pass_query)
                if journal_result:
                    self._apply_source_result(context, "journals", journal_result)
            except Exception as e:
                logger.warning(
                    "heartbeat_journals_second_pass_failed",
                    user_id=str(user_id),
                    error=str(e),
                )
                # « Unreadable is not empty »: without this the register filed
                # a failed journal search as a successful read.
                context.failed_sources.append("journals")

        # Departure advice (P6): consumes the calendar events fetched above.
        # Refusing `calendar` therefore leaves nothing to advise on — the
        # switch stays independent because a user may well want the agenda in
        # the decision without traffic-driven nudges about it.
        if is_source_enabled(user, "departure") and is_source_available(settings, "departure"):
            opened.append("departure")
            try:
                departure = await fetch_departure_advice(
                    user_id, user, settings, context.calendar_events
                )
                self._apply_source_result(context, "departure", departure)
            except Exception as e:
                logger.warning(
                    "heartbeat_departure_second_pass_failed",
                    user_id=str(user_id),
                    error=str(e),
                )
                context.failed_sources.append("departure")

        if is_source_enabled(user, "memories"):
            opened.append("memories")
            try:
                memories_result = await self._fetch_memories(
                    user_id, settings, query=second_pass_query
                )
                if memories_result:
                    self._apply_source_result(context, "memories", memories_result)
            except Exception as e:
                logger.warning(
                    "heartbeat_memories_second_pass_failed",
                    user_id=str(user_id),
                    error=str(e),
                )
                context.failed_sources.append("memories")

        return opened

    def _apply_source_result(
        self,
        context: HeartbeatContext,
        name: str,
        result: Any,
    ) -> None:
        """Apply a source result to the appropriate context fields.

        The correspondence lives in ``source_placement`` rather than in
        branches here: the chain that preceded it carried 35 cyclomatic
        complexity in a file frozen five logical lines below its cap, so a new
        source could not be added without breaking one rule or the other.

        Args:
            context: The context being aggregated.
            name: The source that produced the result.
            result: What it returned. A falsy result places nothing — an empty
                list means the source ran and found nothing, and announcing it
                would put an empty section in front of the decision.
        """
        if not result:
            return

        if name == "weather":
            self._apply_weather(context, result)
            return

        if name == "activity":
            # A pair, and never announced: how long ago somebody spoke is
            # context for the decision, not news to interrupt them with.
            context.last_interaction_at, context.hours_since_last_interaction = result
            return

        placement = SOURCE_PLACEMENTS.get(name)
        if placement is None:
            # Unreachable by construction: `assert_placements_complete` refuses
            # the boot when a gateable source has nowhere to land. Logged
            # rather than dropped, because the silent fallback is what ADR-085
            # forbids and what this extraction closed.
            logger.warning("heartbeat_source_unplaced", source=name)
            return

        setattr(context, placement.field, result)
        if placement.announces:
            context.available_sources.append(name)

    def _apply_weather(self, context: HeartbeatContext, result: Any) -> None:
        """Place the four values one weather fetch returns.

        Hand-placed because they are independent: a forecast change with no
        current reading must not make « weather » an available source.

        Args:
            context: The context being aggregated.
            result: ``(current, changes, location_source, city_name)``.
        """
        weather_current, weather_changes, location_source, city_name = result
        if weather_current:
            context.weather_current = weather_current
            context.available_sources.append("weather")
        if weather_changes:
            context.weather_changes = weather_changes
        if location_source is not None:
            context.weather_location_source = location_source
        if city_name is not None:
            context.weather_location_city = city_name

    # ------------------------------------------------------------------
    # Time context (synchronous, always succeeds)
    # ------------------------------------------------------------------

    def _compute_time_context(self, context: HeartbeatContext, user: Any) -> None:
        """Compute local time context for the user."""
        user_tz = _resolve_user_tz(user)

        now_local = datetime.now(user_tz)
        context.user_local_time = now_local
        context.day_of_week = now_local.strftime("%A")

        hour = now_local.hour
        if hour < 12:
            context.time_of_day = "morning"
        elif hour < 18:
            context.time_of_day = "afternoon"
        else:
            context.time_of_day = "evening"

    # ------------------------------------------------------------------
    # Calendar source
    # ------------------------------------------------------------------

    async def _fetch_calendar(
        self,
        user_id: UUID,
        user: Any,
        settings: Any,
    ) -> list[dict[str, Any]] | None:
        """Fetch upcoming calendar events from the active provider (Google, Apple, or Microsoft).

        Uses dynamic provider resolution to support both Google Calendar and
        Apple Calendar. Resolves the user's preferred default calendar from
        connector preferences.

        Returns:
            List of event dicts or None if unavailable.
        """
        from src.domains.connectors.calendar_access import (
            CalendarAccess,
            open_active_calendar,
        )

        # Provider resolution, credentials, client and the deterministic
        # transport close all live in ``open_active_calendar`` (C8 leak class):
        # this surface, the briefing and the moment detector share one door.
        async with open_active_calendar(user_id) as access:
            if not isinstance(access, CalendarAccess):
                return None

            hours = settings.heartbeat_context_calendar_hours
            now = datetime.now(UTC)
            time_min = now.isoformat()
            time_max = (now + timedelta(hours=hours)).isoformat()

            # Every calendar the account owns, the default first: an invitation
            # sits in the main calendar (``calendar_lists``, owner rule 2026-11-15).
            owned = await read_owned_events(
                access.client,
                access.calendar_id,
                [(time_min, time_max)],
                bound=CALENDAR_WINDOW_READ_MAX,
                fields=["id", "summary", "start", "end", "location"],
            )

            from src.domains.heartbeat.wake_context import merge_wake_events

            soonest = soonest_first(owned.events)[:HEARTBEAT_CONTEXT_CALENDAR_EVENTS_MAX]
            events = merge_wake_events(self._wake, soonest)
            if not events:
                return None

            # Resolve user timezone for display (same source as _compute_time_context)
            user_tz = _resolve_user_tz(user)

            # Extract minimal event data for the prompt, converting times to user timezone
            return [
                {
                    "summary": e.get("summary", "Untitled"),
                    "start": _format_event_time(e.get("start"), user_tz),
                    "end": _format_event_time(e.get("end"), user_tz),
                    "location": e.get("location"),
                    # Raw provider start dict (P6): the departure second pass
                    # needs the real datetime; the prompt renderer ignores it.
                    "start_raw": e.get("start"),
                }
                for e in events
            ]

    # ------------------------------------------------------------------
    # Weather source + change detection
    # ------------------------------------------------------------------

    async def _fetch_weather_with_changes(
        self,
        db: AsyncSession,
        user_id: UUID,
        user: Any,
        settings: Any,
    ) -> tuple[dict[str, Any] | None, list[WeatherChange] | None, str | None, str | None] | None:
        """Fetch current weather and detect upcoming transitions.

        Resolves the effective location via the Phase 3 cascade
        (last-known if opted-in, fresh, and far from home — otherwise home),
        reverse-geocodes it to a city name, and emits the appropriate
        observability metric.

        Returns:
            Tuple of ``(current_weather, changes, location_source, city_name)``
            or ``None`` if unavailable.
        """
        # The instance's Google Weather, the one weather source (ADR-307).
        from src.domains.connectors.weather_provider import open_weather_client

        connector_service = ConnectorService(db)
        client = await open_weather_client(user_id, connector_service)
        if client is None:
            return None

        # Resolve effective location via the Phase 3 cascade
        from src.domains.users.user_location_service import (
            NoLocationAvailableError,
            UserLocationService,
        )
        from src.infrastructure.observability.metrics_heartbeat import (
            heartbeat_weather_location_source_total,
        )

        try:
            effective = await UserLocationService(db).get_effective_location_for_proactive(user)
        except NoLocationAvailableError:
            return None

        lat = effective.lat
        lon = effective.lon
        source = effective.source
        heartbeat_weather_location_source_total.labels(source=source).inc()

        # Fetch current + forecast + city (reverse geocode) in parallel
        from src.domains.connectors.geocoding import resolve_city_name

        # The key and the location are read; end their transaction before the
        # three provider calls, so no pooled connection waits on them (ADR-304).
        await db.commit()
        try:
            results = await asyncio.gather(
                client.get_current_weather(lat=lat, lon=lon, units="metric"),
                client.get_forecast(lat=lat, lon=lon, units="metric", cnt=16),
                resolve_city_name(lat=lat, lon=lon),
                return_exceptions=True,
            )
        finally:
            # Deterministic close of the pooled httpx client (leak fix) —
            # same pattern as briefing/fetchers.py.
            await client.close()
        current_result: dict[str, Any] | BaseException = results[0]
        forecast_result: dict[str, Any] | BaseException = results[1]
        city_result: str | None | BaseException = results[2]

        current = None
        if not isinstance(current_result, BaseException):
            current = current_result
            # The person's place, read now: the companion shows it too (ADR-294).
            await publish_companion_weather(user_id, current)

        changes = None
        if not isinstance(forecast_result, BaseException) and current:
            user_tz = _resolve_user_tz(user)

            hourly = forecast_result.get("list", [])
            changes = self._detect_weather_changes(current, hourly, user_tz, settings)

        city: str | None = None
        if isinstance(city_result, str):
            city = city_result

        return current, changes, source, city

    def _detect_weather_changes(
        self,
        current: dict[str, Any],
        hourly: list[dict[str, Any]],
        user_tz: ZoneInfo,
        settings: Any,
    ) -> list[WeatherChange]:
        """Delegate to the extracted pure rules (see ``context_sources``)."""
        return detect_weather_changes(current, hourly, user_tz, settings)

    # ------------------------------------------------------------------
    # Emails source (unread inbox)
    # ------------------------------------------------------------------

    async def _fetch_emails(
        self,
        user_id: UUID,
        user: Any,
        settings: Any,
    ) -> list[dict[str, str]] | None:
        """Today's unread mail still awaiting the person, from the active provider.

        Opens through the shared door (Google Gmail, Apple Email, Microsoft
        Outlook); what is listed, and why, is ``mail_context.unread_mail_summaries``.

        Returns:
            List of email summary dicts or None if unavailable.
        """
        from src.domains.connectors.active_client import ActiveClient, open_active_client

        async with open_active_client("email", user_id) as opened:
            if not isinstance(opened, ActiveClient):
                return None
            return await unread_mail_summaries(opened.client, user_id, user, settings, self._wake)

    # ------------------------------------------------------------------
    # Interests source
    # ------------------------------------------------------------------

    async def _fetch_interests(
        self,
        db: AsyncSession,
        user_id: UUID,
    ) -> list[dict[str, str]] | None:
        """Fetch a subject-diverse sample of user interest topics (ADR-135).

        Replaces the historical top-30%-by-weight fetch whose fixed composition
        anchored the decision LLM on the same topics (A24 near-daily in prod).
        Logic lives in `interest_context.fetch_varied_interest_topics`.

        Returns:
            List of {topic} dicts or None if unavailable.
        """
        from src.domains.heartbeat.interest_context import fetch_varied_interest_topics

        return await fetch_varied_interest_topics(db, user_id)

    # ------------------------------------------------------------------
    # Memories source
    # ------------------------------------------------------------------

    async def _fetch_memories(
        self,
        user_id: UUID,
        settings: Any,
        query: str = "",
    ) -> list[str] | None:
        """Fetch relevant user memories from LangGraph Store.

        Second-pass source (P8): the caller passes the dynamic query built
        from the aggregated context so memory selection follows the actual
        notification cycle instead of a fixed anchor. Falls back to the
        historical static query when the aggregated context is empty.

        Args:
            user_id: User UUID.
            settings: App settings (memory limit).
            query: Dynamic semantic search query ("" → static fallback).

        Returns:
            List of memory content strings or None if unavailable.
        """
        limit = settings.heartbeat_context_memory_limit

        # Use centralized embedding cache (text-hash keyed → computed once, then cached)
        from src.infrastructure.llm.user_message_embedding import get_or_compute_embedding

        search_query = query or "important upcoming events preferences routines"
        # An internal retrieval query, not something the user typed.
        query_embedding = await get_or_compute_embedding(
            message=search_query,
            is_conversational=False,
        )

        if not query_embedding:
            return None

        async with get_db_context() as db:
            from src.domains.memories.repository import MemoryRepository

            repo = MemoryRepository(db)
            results = await repo.search_by_relevance(
                user_id=user_id,
                query_embedding=query_embedding,
                limit=limit,
                min_score=0.3,
                with_vectors=False,
            )

        if not results:
            return None

        memories = []
        for memory, _score in results:
            content = memory.content or ""
            if content:
                memories.append(content[:200])  # Truncate to save tokens

        return memories if memories else None

    # ------------------------------------------------------------------
    # Activity source
    # ------------------------------------------------------------------

    async def _fetch_activity(
        self,
        db: AsyncSession,
        user_id: UUID,
    ) -> tuple[datetime, float] | None:
        """Get last user interaction time (thin delegate).

        Reads the ONE definition of « last seen » — message or reading
        presence, whichever is later (``conversations/activity_probe``).

        Returns:
            Tuple of (last_interaction_at, hours_since) or None.
        """
        last_at = await fetch_last_seen_at(user_id, db)
        if last_at is None:
            return None
        return last_at, (datetime.now(UTC) - last_at).total_seconds() / 3600

    # ------------------------------------------------------------------
    # Recent heartbeats (anti-redundancy)
    # ------------------------------------------------------------------

    async def _fetch_recent_heartbeats(
        self,
        db: AsyncSession,
        user_id: UUID,
        user: Any,
    ) -> list[dict[str, str]] | None:
        """Fetch recent heartbeat notifications for anti-redundancy.

        The window carries CONTENT excerpts (ADR-135): a source-only summary
        let the decision LLM repeat a topic it had already used through a
        different source (memories, journals), which is exactly how the same
        motifs resurfaced day after day.

        Returns:
            List of {sources_used, decision_reason, created_at, content} dicts
            with created_at converted to the user's local timezone.
        """
        settings = get_settings()
        repo = HeartbeatNotificationRepository(db)
        notifications = await repo.get_recent_by_user(
            user_id,
            limit=settings.heartbeat_recent_window_count,
            max_age_days=settings.heartbeat_recent_window_days,
        )

        if not notifications:
            return None

        user_tz = _resolve_user_tz(user)
        return [
            {
                "sources_used": n.sources_used,
                "decision_reason": n.decision_reason or "N/A",
                "created_at": _format_utc_datetime(n.created_at, user_tz),
                "content": (n.content or "")[:HEARTBEAT_CONTENT_EXCERPT_CHARS],
            }
            for n in notifications
        ]

    # ------------------------------------------------------------------
    # Recent interest notifications (cross-type dedup)
    # ------------------------------------------------------------------

    async def _fetch_recent_interest_notifications(
        self,
        db: AsyncSession,
        user_id: UUID,
        user: Any,
    ) -> list[dict[str, str]] | None:
        """Fetch recent interest notifications for cross-type dedup.

        Direct SQL JOIN query since InterestNotificationRepository lacks
        a suitable method combining topic name + created_at.

        Returns:
            List of {topic, created_at} dicts with created_at converted
            to the user's local timezone.
        """
        result = await db.execute(
            select(
                InterestNotification.created_at,
                UserInterest.topic,
            )
            .join(
                UserInterest,
                InterestNotification.interest_id == UserInterest.id,
            )
            .where(InterestNotification.user_id == user_id)
            .order_by(InterestNotification.created_at.desc())
            .limit(5)
        )
        rows = result.all()

        if not rows:
            return None

        user_tz = _resolve_user_tz(user)
        return [
            {
                "topic": row.topic,
                "created_at": _format_utc_datetime(row.created_at, user_tz),
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Birthdays (P7) + other proactive surfaces (P10) — extracted sources
    # ------------------------------------------------------------------

    async def _fetch_birthdays(
        self,
        user_id: UUID,
        user: Any,
        settings: Any,
    ) -> list[dict[str, Any]] | None:
        """Delegate to the extracted source (see ``context_sources``)."""
        return await fetch_birthdays_context(user_id, user, settings)

    async def _fetch_recent_other_notifications(
        self,
        db: AsyncSession,
        user_id: UUID,
        user: Any,
    ) -> list[dict[str, str]] | None:
        """Delegate to the extracted source (see ``context_sources``)."""
        return await fetch_recent_other_notifications(db, user_id, user)

    # ------------------------------------------------------------------
    # Journals (Personal Journals — semantic relevance search)
    # ------------------------------------------------------------------

    async def _fetch_journals(
        self,
        user_id: UUID,
        user: Any,
        query: str = "",
    ) -> list[dict[str, str]] | None:
        """Fetch relevant journal entries for heartbeat context enrichment.

        Uses semantic search with a dynamic query built from the
        aggregated heartbeat context to find journal entries that
        are specifically relevant to the current notification cycle.
        Skipped if journals are disabled for the user.

        Args:
            user_id: User UUID
            user: User model instance
            query: Semantic search query (built from aggregated context)

        Returns:
            List of journal entry dicts, or None if disabled/empty
        """
        # Skip if journals disabled
        # Check user-level journals flag (fall back to system default)
        if not await _journals_enabled(user):
            return None

        try:
            from src.domains.journals.context_builder import build_journal_context

            search_query = query or "user preferences observations patterns priorities"
            block, debug, _ids = await build_journal_context(
                user_id=user_id,
                query=search_query,
                db=self._db,
                max_results_override=get_settings().journal_react_context_max_entries,
                include_entries=True,
            )
            if not block or not debug:
                return None

            return [
                {
                    "title": entry["full_title"],
                    "content_preview": (
                        f"[confidence={entry['confidence']} | revision={entry['revision']}] "
                        f"{entry['content']}"
                    ),
                    "theme": entry["theme"],
                    "mood": entry["mood"],
                    "date": entry["date"],
                    "score": str(entry["score"]),
                }
                for entry in debug["entries"]
                if entry["injected"]
            ]

        except Exception as e:
            logger.warning(
                "heartbeat_journals_fetch_failed",
                user_id=str(user_id),
                error=str(e),
            )
            return None

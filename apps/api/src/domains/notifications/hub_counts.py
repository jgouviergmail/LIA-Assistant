"""Exact per-section notification totals, with unknown counts on source failure.

The hub stacks five folded sections, and each badge answers the question the
reader actually asks before unfolding: *is there anything in there?* That total
used to come from the paginated read the fold gated, so the badge said `—`
until the section was opened — the one number that decides whether to open a
section could only be had by opening it.

**One request, not five and not zero.** Five separate counts at mount would be
the client-side scatter the capability map exists to remove (ADR-204), with
five chances for two answers to disagree about the same account. And "a folded
section costs no request" (ADR-202) was never about arithmetic: it was about
not paying for ROWS nobody is looking at. A count is an aggregate over an
indexed column; the page, with its rows and its joins, still waits for the
fold.

Same shape as ``domains/capabilities/service.py``: independent probes gathered
with ``asyncio.gather``, **each on its own session** (an ``AsyncSession`` is not
safe for concurrent use), and every probe failing SOFT — one unreachable table
silences one badge rather than taking the hub down.

Each count comes from the SAME filter as the page it describes, by calling the
same repository the page calls. A total assembled from a different filter is
worse than no total at all (ADR-185).

**Today** (owner request 2026-12-18): beside its total, each section says how many
of its rows are dated on the person's calendar day — the instant the row shows (a
message's delivery, a reminder's ringing, a routine's next run). Both figures come
from ONE statement over the section's own rows (``database/day_tally.py``), and the
day is cut at the person's midnights, in their zone, never at the server's.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy import select

from src.core.config import settings
from src.core.exceptions import AuthorizationError
from src.core.local_day import local_day_bounds, local_today
from src.core.time_utils import now_utc, resolve_user_timezone
from src.domains.proactive_discussions.openings import tally_openings
from src.domains.sms.models import SmsMessage
from src.domains.sms.read_authority import require_read
from src.domains.sms.repository import received_only
from src.domains.weather_alerts.repository import WeatherAlertFiringRepository
from src.infrastructure.database.day_tally import DayTally, DayWindow, read_day_tally
from src.infrastructure.database.session import get_db_context

if TYPE_CHECKING:  # pragma: no cover - typing only, breaks an import cycle
    from src.domains.users.models import User

logger = structlog.get_logger(__name__)

#: What a section the instance does not serve counts: nothing, read from no table.
_NOTHING = DayTally(total=0, today=0)


@dataclass(frozen=True)
class HubDayCounts:
    """How many rows of each section are dated on the person's day; None when unknown.

    Same sections as :class:`HubCounts`, each read from the same statement as its total.
    ``ends_at`` is the person's next midnight: past it these figures describe yesterday,
    so a page left open reads them again then.
    """

    ends_at: datetime | None = None
    peer_messages: int | None = None
    proactive: int | None = None
    interests: int | None = None
    reminders: int | None = None
    scheduled: int | None = None
    offers: int | None = None
    workboard: int | None = None
    discussions: int | None = None
    sms: int | None = None
    weather_alerts: int | None = None


@dataclass(frozen=True)
class HubCounts:
    """One exact total per hub section, and the person's day of each.

    Attributes:
        peer_messages: Relayed messages delivered, both directions.
        proactive: Proactive notifications ever sent.
        interests: Interest notifications ever sent.
        reminders: Reminders still waiting — this one is the FUTURE, not a
            history: a reminder is deleted the instant it fires.
        scheduled: Scheduled routines the account owns.
        offers: OPEN habit proposals (ADR-375) — like reminders, this one is
            a to-decide set, not a history.
        workboard: Tickets that NEED the reader — a run stopped and waiting for
            them, or something late on their board (ADR-276). A to-decide set
            like the two above, never a tally of everything they own.
        discussions: Proactive discussion openings still shown in the
            conversation (ADR-358), from the history page's own filter.
        sms: Retained SMS, None when the source is unavailable.
        weather_alerts: Recorded weather alert firings across all delivery statuses.
        today: How many rows of each section are dated on the person's day.
    """

    peer_messages: int | None
    proactive: int | None
    interests: int | None
    reminders: int | None
    scheduled: int | None
    offers: int | None
    workboard: int | None
    discussions: int | None = 0
    sms: int | None = None
    weather_alerts: int | None = None
    today: HubDayCounts = field(default_factory=HubDayCounts)


def person_day(user: User, now: datetime) -> DayWindow:
    """The person's calendar day at ``now``, as the instants of its two midnights.

    Args:
        user: The account; its display timezone decides where the day starts.
        now: The instant the hub is read at.

    Returns:
        The ``[start, end)`` window of the day ``now`` falls on where they live.
    """
    zone = resolve_user_timezone(user)
    return local_day_bounds(local_today(now, zone), zone)


async def _sms(user_id: UUID, day: DayWindow) -> DayTally:
    if not settings.sms_enabled:
        return _NOTHING
    async with get_db_context() as db:
        try:
            await require_read(db, user_id, assistant=False)
        except AuthorizationError as error:
            if (
                isinstance(error.detail, dict)
                and error.detail.get("error_code") == "SERVICE_UNAVAILABLE"
            ):
                raise
            return _NOTHING
        received = select(SmsMessage.id).where(SmsMessage.user_id == user_id, received_only())
        return await read_day_tally(db, received, SmsMessage.received_at, day)


async def _safe_sms(user_id: UUID, day: DayWindow) -> DayTally | None:
    try:
        return await _sms(user_id, day)
    except Exception as exc:
        logger.warning("sms_hub_count_unavailable", error_type=type(exc).__name__)
        return None


async def _safe_tally(section: str, probe: Coroutine[None, None, DayTally]) -> DayTally | None:
    """Await one probe; an unreadable source has no count.

    Args:
        section: Which badge this counts, for the log line only.
        probe: The counting coroutine. Awaited exactly once — a coroutine
            handed to this function is always consumed, never dropped.

    Returns:
        The exact figures, or None when the read failed.
    """
    try:
        return await probe
    except Exception as exc:  # noqa: BLE001 — a probe degrades, it never fails
        logger.warning("hub_count_probe_failed", section=section, error_type=type(exc).__name__)
        return None


async def _peer_messages(user_id: UUID, day: DayWindow) -> DayTally:
    """Relayed messages — nothing without a query when the instance disabled peers.

    Gate-keeper (ADR-061): the hub does not render that section at all, so
    counting it would be two SQL statements for a badge nobody can see.
    """
    if not settings.peers_enabled:
        return _NOTHING
    async with get_db_context() as db:
        from src.domains.peers.repository import PeersRepository

        return await PeersRepository(db).tally_delivered_messages(user_id, day)


async def _proactive(user_id: UUID, day: DayWindow) -> DayTally:
    """Proactive notifications — nothing without a query when heartbeat is off."""
    if not settings.heartbeat_enabled:
        return _NOTHING
    async with get_db_context() as db:
        from src.domains.heartbeat.repository import HeartbeatNotificationRepository

        return await HeartbeatNotificationRepository(db).tally_history_for_user(user_id, day)


async def _interests(user_id: UUID, day: DayWindow) -> DayTally:
    async with get_db_context() as db:
        from src.domains.interests.notification_repository import InterestNotificationRepository

        return await InterestNotificationRepository(db).tally_history_for_user(user_id, day)


async def _weather_alerts(user_id: UUID, day: DayWindow) -> DayTally:
    """Read the weather history badge where the deployment mounts that history."""
    if not settings.weather_alerts_enabled:
        return _NOTHING
    async with get_db_context() as db:
        return await WeatherAlertFiringRepository(db).tally_for_user(user_id, day)


async def _reminders(user_id: UUID, day: DayWindow) -> DayTally:
    async with get_db_context() as db:
        from src.domains.reminders.repository import ReminderRepository

        return await ReminderRepository(db).tally_pending_for_user(user_id, day)


async def _scheduled(user_id: UUID, day: DayWindow) -> DayTally:
    async with get_db_context() as db:
        from src.domains.scheduled_actions.repository import ScheduledActionRepository

        return await ScheduledActionRepository(db).tally_for_user(user_id, day)


async def _workboard(user_id: UUID, now: datetime, day: DayWindow) -> DayTally:
    """Tickets waiting on the reader — nothing without a query when the board is off.

    Gate-keeper (ADR-061): the hub does not render the section at all, so
    counting it would be a statement per hub load for a badge nobody sees.

    Args:
        user_id: Whose board.
        now: The instant lateness is judged against.
        day: The person's local day, as instants.

    Returns:
        The exact number of tickets needing them, and how many fall due today.
    """
    if not getattr(settings, "workboard_enabled", False):
        return _NOTHING
    async with get_db_context() as db:
        from src.domains.workboard.repository import WorkboardRepository

        # The AGGREGATE alone: the badge needs the figures, and asking for a page
        # of them costs a second statement and a row nobody looks at, on every
        # dashboard load. The predicate is the section's own, so the two can
        # never disagree about what « needs me » means.
        return await WorkboardRepository(db).tally_needs_me(user_id, now, day)


async def _discussions(user_id: UUID, day: DayWindow) -> DayTally:
    """Openings LIA started — counted whether or not the producer runs today.

    The history stays readable with the producer off (ADR-358), so its badge
    does too; the section itself follows the capability switch client-side.
    """
    async with get_db_context() as db:
        return await tally_openings(db, user_id, day)


async def _offers(user: User, day: DayWindow) -> DayTally:
    """Open habit proposals (ADR-375) — nothing without a query when habits are off.

    Args:
        user: The authenticated user row (its own switch is read from it).
        day: The person's local day, as instants.

    Returns:
        The exact number of proposals waiting for the person's decision, and how
        many opened today.
    """
    from src.domains.habits.capability import proposals_served

    if not await proposals_served(user):
        return _NOTHING
    async with get_db_context() as db:
        from src.domains.habits.proposal_repository import HabitProposalRepository

        return await HabitProposalRepository(db).tally_open(user.id, day)


def _total(tally: DayTally | None) -> int | None:
    return None if tally is None else tally.total


def _today(tally: DayTally | None) -> int | None:
    return None if tally is None else tally.today


async def resolve_hub_counts(user: User) -> HubCounts:
    """Every hub badge, in one pass.

    Args:
        user: The authenticated user row.

    Returns:
        Exact totals and the person's day of each; a section whose source could not
        be read has neither (None).
    """
    user_id: UUID = user.id
    now = now_utc()
    day = person_day(user, now)
    tallies, sms = await asyncio.gather(
        asyncio.gather(
            _safe_tally("peer_messages", _peer_messages(user_id, day)),
            _safe_tally("proactive", _proactive(user_id, day)),
            _safe_tally("interests", _interests(user_id, day)),
            _safe_tally("reminders", _reminders(user_id, day)),
            _safe_tally("scheduled", _scheduled(user_id, day)),
            _safe_tally("offers", _offers(user, day)),
            _safe_tally("workboard", _workboard(user_id, now, day)),
            _safe_tally("discussions", _discussions(user_id, day)),
            _safe_tally("weather_alerts", _weather_alerts(user_id, day)),
        ),
        _safe_sms(user_id, day),
    )
    (
        peer_messages,
        proactive,
        interests,
        reminders,
        scheduled,
        offers,
        workboard,
        discussions,
        weather_alerts,
    ) = tallies
    return HubCounts(
        peer_messages=_total(peer_messages),
        proactive=_total(proactive),
        interests=_total(interests),
        reminders=_total(reminders),
        scheduled=_total(scheduled),
        offers=_total(offers),
        workboard=_total(workboard),
        discussions=_total(discussions),
        sms=_total(sms),
        weather_alerts=_total(weather_alerts),
        today=HubDayCounts(
            ends_at=day[1],
            peer_messages=_today(peer_messages),
            proactive=_today(proactive),
            interests=_today(interests),
            reminders=_today(reminders),
            scheduled=_today(scheduled),
            offers=_today(offers),
            workboard=_today(workboard),
            discussions=_today(discussions),
            sms=_today(sms),
            weather_alerts=_today(weather_alerts),
        ),
    )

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
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy import func, select

from src.core.config import settings
from src.core.exceptions import AuthorizationError
from src.domains.proactive_discussions.openings import count_openings
from src.domains.sms.models import SmsMessage
from src.domains.sms.read_authority import require_read
from src.domains.sms.repository import received_only
from src.domains.weather_alerts.repository import WeatherAlertFiringRepository
from src.infrastructure.database.session import get_db_context

if TYPE_CHECKING:  # pragma: no cover - typing only, breaks an import cycle
    from src.domains.users.models import User

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class HubCounts:
    """One exact total per hub section.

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


async def _sms(user_id: UUID) -> int:
    if not settings.sms_enabled:
        return 0
    async with get_db_context() as db:
        try:
            await require_read(db, user_id, assistant=False)
        except AuthorizationError as error:
            if (
                isinstance(error.detail, dict)
                and error.detail.get("error_code") == "SERVICE_UNAVAILABLE"
            ):
                raise
            return 0
        return int(
            await db.scalar(
                select(func.count())
                .select_from(SmsMessage)
                .where(SmsMessage.user_id == user_id, received_only())
            )
            or 0
        )


async def _safe_sms(user_id: UUID) -> int | None:
    try:
        return await _sms(user_id)
    except Exception as exc:
        logger.warning("sms_hub_count_unavailable", error_type=type(exc).__name__)
        return None


async def _safe_count(section: str, probe: Coroutine[None, None, int]) -> int | None:
    """Await one probe; an unreadable source has no count.

    Args:
        section: Which badge this counts, for the log line only.
        probe: The counting coroutine. Awaited exactly once — a coroutine
            handed to this function is always consumed, never dropped.

    Returns:
        The exact count, or None when the read failed.
    """
    try:
        return await probe
    except Exception as exc:  # noqa: BLE001 — a probe degrades, it never fails
        logger.warning("hub_count_probe_failed", section=section, error_type=type(exc).__name__)
        return None


async def _peer_messages(user_id: UUID) -> int:
    """Relayed messages — 0 without a query when the instance disabled peers.

    Gate-keeper (ADR-061): the hub does not render that section at all, so
    counting it would be two SQL statements for a badge nobody can see.
    """
    if not settings.peers_enabled:
        return 0
    async with get_db_context() as db:
        from src.domains.peers.repository import PeersRepository

        return await PeersRepository(db).count_delivered_messages(user_id)


async def _proactive(user_id: UUID) -> int:
    """Proactive notifications — 0 without a query when heartbeat is off."""
    if not settings.heartbeat_enabled:
        return 0
    async with get_db_context() as db:
        from src.domains.heartbeat.repository import HeartbeatNotificationRepository

        return await HeartbeatNotificationRepository(db).count_history_for_user(user_id)


async def _interests(user_id: UUID) -> int:
    async with get_db_context() as db:
        from src.domains.interests.notification_repository import InterestNotificationRepository

        return await InterestNotificationRepository(db).count_history_for_user(user_id)


async def _weather_alerts(user_id: UUID) -> int:
    """Read the weather history badge where the deployment mounts that history."""
    if not settings.weather_alerts_enabled:
        return 0
    async with get_db_context() as db:
        return await WeatherAlertFiringRepository(db).count_for_user(user_id)


async def _reminders(user_id: UUID) -> int:
    async with get_db_context() as db:
        from src.domains.reminders.repository import ReminderRepository

        return await ReminderRepository(db).count_pending_for_user(user_id)


async def _scheduled(user_id: UUID) -> int:
    async with get_db_context() as db:
        from src.domains.scheduled_actions.repository import ScheduledActionRepository

        return await ScheduledActionRepository(db).count_for_user(user_id)


async def _workboard(user_id: UUID) -> int:
    """Tickets waiting on the reader — 0 without a query when the board is off.

    Gate-keeper (ADR-061): the hub does not render the section at all, so
    counting it would be a statement per hub load for a badge nobody sees.

    Args:
        user_id: Whose board.

    Returns:
        The exact number of tickets needing them.
    """
    if not getattr(settings, "workboard_enabled", False):
        return 0
    async with get_db_context() as db:
        from src.core.time_utils import now_utc
        from src.domains.workboard.repository import WorkboardRepository

        # The AGGREGATE alone: the badge needs the total, and asking for a page
        # of it costs a second statement and a row nobody looks at, on every
        # dashboard load. The predicate is the section's own, so the two can
        # never disagree about what « needs me » means.
        return await WorkboardRepository(db).count_needs_me(user_id, now_utc())


async def _discussions(user_id: UUID) -> int:
    """Openings LIA started — counted whether or not the producer runs today.

    The history stays readable with the producer off (ADR-358), so its badge
    does too; the section itself follows the capability switch client-side.
    """
    async with get_db_context() as db:
        return await count_openings(db, user_id)


async def _offers(user: User) -> int:
    """Open habit proposals (ADR-375) — 0 without a query when habits are off.

    Args:
        user: The authenticated user row (its own switch is read from it).

    Returns:
        The exact number of proposals waiting for the person's decision.
    """
    from src.domains.habits.capability import proposals_served

    if not await proposals_served(user):
        return 0
    async with get_db_context() as db:
        from src.domains.habits.proposal_repository import HabitProposalRepository

        return await HabitProposalRepository(db).count_open(user.id)


async def resolve_hub_counts(user: User) -> HubCounts:
    """Every hub badge, in one pass.

    Args:
        user: The authenticated user row.

    Returns:
        Exact totals; SMS remains unknown (None) when its source is unavailable.
    """
    user_id: UUID = user.id
    counts, sms = await asyncio.gather(
        asyncio.gather(
            _safe_count("peer_messages", _peer_messages(user_id)),
            _safe_count("proactive", _proactive(user_id)),
            _safe_count("interests", _interests(user_id)),
            _safe_count("reminders", _reminders(user_id)),
            _safe_count("scheduled", _scheduled(user_id)),
            _safe_count("offers", _offers(user)),
            _safe_count("workboard", _workboard(user_id)),
            _safe_count("discussions", _discussions(user_id)),
            _safe_count("weather_alerts", _weather_alerts(user_id)),
        ),
        _safe_sms(user_id),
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
    ) = counts
    return HubCounts(
        peer_messages=peer_messages,
        proactive=proactive,
        interests=interests,
        reminders=reminders,
        scheduled=scheduled,
        offers=offers,
        workboard=workboard,
        discussions=discussions,
        sms=sms,
        weather_alerts=weather_alerts,
    )

"""Source fetchers — one pure async function per dashboard card.

The Workboard card's fetcher lives in ``workboard_card.py``, the SMS card's in
``sms_context.py``, the weather card's (and a weather routine's) in
``weather_fetchers.py``.

Contract per fetcher:
- Returns a populated *Data pydantic model on success (may have empty items list).
- Raises ConnectorNotConfiguredError if the user has no active connector for the source.
- Raises ConnectorAccessError on a recoverable connector failure (token expired, etc.).
- Any other exception is caught upstream by BriefingService._section() and mapped to ERROR.

CRITICAL — DB SESSIONS:
SQLAlchemy AsyncSession does NOT allow concurrent operations on a single session
(`InvalidRequestError: concurrent operations are not permitted`). Since the
BriefingService runs 9 fetchers in parallel via asyncio.gather, each fetcher
MUST acquire its own session via `get_db_context()` and never share the
request-scoped session injected by FastAPI Depends.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, NoReturn
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import structlog

from src.core.config import settings
from src.core.constants import (
    CALENDAR_WINDOW_READ_MAX,
    HEALTH_METRICS_USER_TOGGLE_ATTR,
    TASK_LISTS_READ_MAX,
)
from src.core.exceptions import ConnectorAPIError, MaxRetriesExceededError
from src.core.time_utils import resolve_user_timezone
from src.domains.agents.services.qualification.publication import source_binding
from src.domains.briefing.classification import classify_briefing_items
from src.domains.briefing.constants import (
    BRIEFING_TASKS_PAGES_MAX,
    ERROR_CODE_CONNECTOR_OAUTH_EXPIRED,
)
from src.domains.briefing.exceptions import (
    ConnectorAccessError,
    ConnectorNotConfiguredError,
)
from src.domains.briefing.exceptions import (
    classify_http_error as _classify_http_error,
)
from src.domains.briefing.formatters import (
    daily_average_from_breakdown,
    extract_today_value_from_summary,
    format_agenda_event,
    format_email_item,
    format_reminder_item,
    is_event_past,
    make_health_summary_item,
)
from src.domains.briefing.schemas import (
    AgendaData,
    BirthdaysData,
    DocumentItem,
    DocumentsData,
    ForYouAutomationItem,
    ForYouData,
    ForYouLoopItem,
    HealthData,
    MailsData,
    RemindersData,
    TasksData,
)
from src.domains.briefing.tasks_card import card_items, card_rows, in_window, provider_due_max
from src.domains.connectors.clients.calendar_lists import event_key, read_owned_events
from src.domains.connectors.clients.event_order import soonest_first
from src.domains.connectors.clients.normalizers.calendar_links import CONFERENCE_FIELDS
from src.domains.connectors.clients.task_lists import TaskListing, read_every_task_list
from src.domains.connectors.mail_authorship import attach_mail_authorship
from src.domains.connectors.mail_reply_states import attach_reply_states
from src.domains.connectors.readable_mail import search_readable_mail
from src.domains.health_metrics.service import HealthMetricsService
from src.domains.reminders.service import ReminderService
from src.domains.shared.commercial_content import commercial_mail
from src.domains.shared.lia_own_mail import lia_addresses_of
from src.infrastructure.database.session import get_db_context
from src.infrastructure.owner_identity_reader import load_owner_identity

if TYPE_CHECKING:
    from src.domains.connectors.active_client import ActiveClient
    from src.domains.connectors.clients.protocols import EmailClientProtocol
    from src.domains.scheduled_actions.models import ScheduledAction
    from src.domains.users.models import User

logger = structlog.get_logger(__name__)


# =============================================================================
# Agenda (multi-provider)
# =============================================================================


async def fetch_agenda(
    *,
    user: User,
    user_tz: ZoneInfo,
    language: str,
    lookahead_hours: int | None = None,
    qualify_items: bool = True,
) -> AgendaData:
    """Fetch the next ~24 h calendar events from the active provider.

    Uses dynamic provider resolution + the user's preferred default calendar
    (mirrors the heartbeat aggregator pattern — users with a non-primary
    default calendar see their actual events). The ``language`` argument is
    forwarded to ``format_agenda_event`` so event times are rendered in the
    user's locale (today / tomorrow / dd-mm-yyyy ordering).

    ``lookahead_hours`` narrows or widens the window for a reader with its own
    — a calendar routine asking « within the next N hours » (ADR-322) — and
    defaults to the card's ``briefing_agenda_lookahead_hours``.

    Raises:
        ConnectorNotConfiguredError: if no active calendar connector for the user.
        ConnectorAccessError: on credential resolution failure or HTTP error.
    """
    from src.domains.connectors.calendar_access import (
        CalendarUnavailable,
        open_active_calendar,
    )

    async with open_active_calendar(user.id) as access:
        # The refusal is NAMED, so the two sentences a reader may need stay
        # distinct: "connect a calendar" and "your connection expired".
        if access is CalendarUnavailable.NO_CREDENTIALS:
            raise ConnectorAccessError(
                "calendar",
                ERROR_CODE_CONNECTOR_OAUTH_EXPIRED,
                "Credentials missing or refresh failed",
            )
        if isinstance(access, CalendarUnavailable):
            raise ConnectorNotConfiguredError("calendar")

        now = datetime.now(UTC)
        window = timedelta(hours=lookahead_hours or settings.briefing_agenda_lookahead_hours)
        try:
            # Every calendar the account owns, the configured default first: an
            # invitation sits in the main calendar whichever one events are
            # created in (``calendar_lists``, owner rule 2026-11-15).
            owned = await read_owned_events(
                access.client,
                access.calendar_id,
                [(now.isoformat(), (now + window).isoformat())],
                bound=CALENDAR_WINDOW_READ_MAX,
                fields=["id", "summary", "start", "end", "location", *CONFERENCE_FIELDS],
            )
        except (TimeoutError, httpx.HTTPError) as exc:
            raise ConnectorAccessError("calendar", _classify_http_error(exc), str(exc)) from exc

        binding = source_binding(access.client)
        provider = getattr(access.connector_type, "value", "")
        default_id = access.calendar_id

    if owned.cut:
        logger.info("briefing_agenda_read_in_part", user_id=str(user.id))
    # Drop any event whose end is already past (defensive — Google's timeMin
    # filter is end-time-based but edge cases like all-day events ending at
    # midnight may still slip through), then the soonest across the calendars,
    # each carrying the calendar it was read in (its container, its link).
    upcoming = [
        {**event, "calendar_id": owned.calendar_of.get(event_key(event), default_id)}
        for event in soonest_first(owned.events)
        if not is_event_past(event, now, user_tz)
    ][: settings.briefing_max_agenda_items]
    upcoming = await classify_briefing_items(
        upcoming,
        kind="event",
        user_id=user.id,
        provider=provider,
        binding=binding if qualify_items else "",
        timezone=str(user_tz),
        container=default_id,
    )
    return AgendaData(
        events=[
            format_agenda_event(e, user_tz, language, calendar_id=str(e["calendar_id"]))
            for e in upcoming
        ]
    )


# =============================================================================
# Mails (multi-provider)
# =============================================================================


@dataclass(frozen=True, slots=True)
class PersonMailbox:
    """A person's own mailbox, open.

    Attributes:
        user_id: Whose.
        opened: The provider's client, live for the length of the ``async with``.
        lia_addresses: Which mailboxes are LIA's own for them, asked once: every
            reading sets aside what LIA exchanged with the person.
    """

    user_id: UUID
    opened: ActiveClient
    lia_addresses: frozenset[str]

    @property
    def client(self) -> EmailClientProtocol:
        """The provider's client."""
        client: EmailClientProtocol = self.opened.client
        return client


@asynccontextmanager
async def open_person_mailbox(user_id: UUID) -> AsyncIterator[PersonMailbox]:
    """The person's mailbox through the shared door (ADR-304).

    No session is held while the mailbox answers, and its transport is closed on
    every path.

    Args:
        user_id: Whose mailbox.

    Yields:
        The open mailbox.

    Raises:
        ConnectorNotConfiguredError: They have no active mail connector.
        ConnectorAccessError: Its credentials are missing or could not be renewed.
    """
    from src.domains.connectors.active_client import (
        ActiveClient,
        ClientUnavailable,
        open_active_client,
    )

    async with open_active_client("email", user_id) as opened:
        if opened is ClientUnavailable.NO_CREDENTIALS:
            raise ConnectorAccessError(
                "email",
                ERROR_CODE_CONNECTOR_OAUTH_EXPIRED,
                "Credentials missing or refresh failed",
            )
        if not isinstance(opened, ActiveClient):
            raise ConnectorNotConfiguredError("email")
        yield PersonMailbox(
            user_id=user_id, opened=opened, lia_addresses=await lia_addresses_of(user_id)
        )


@contextmanager
def mail_access_failures() -> Iterator[None]:
    """Name a mailbox that could not be reached by its connector's bounded code.

    Raises:
        ConnectorAccessError: The reading timed out, or its transport failed.
    """
    try:
        yield
    except (TimeoutError, httpx.HTTPError) as exc:
        raise ConnectorAccessError("email", _classify_http_error(exc), str(exc)) from exc


async def search_unread_inbox(
    mailbox: PersonMailbox, *, scan_max: int | None = None
) -> list[dict[str, Any]]:
    """The latest unread INBOX messages: the card's number, or ``scan_max``.

    Not date-filtered: the reader wants every unread, whenever it arrived.
    LIA's own traffic is read past — its SMS command e-mails (spec 2026-11-18:
    their subject is the sending code) and what it sent from its own mailbox
    (spec 2026-12-23: its notification is not mail awaiting the person) — because
    a model qualifies the card; the card's exact total, the mailbox's own figure,
    stands beside.

    The card and a routine's check (``awaited_mail``) ask for the SAME page, so that
    a provider whose searches are cached serves the second from the first.

    Args:
        mailbox: The open mailbox.
        scan_max: How many messages to read, for a reader that tells fewer.

    Returns:
        The messages, the newest first.

    Raises:
        ConnectorAccessError: The mailbox could not be reached.
    """
    with mail_access_failures():
        found = await search_readable_mail(
            mailbox.client,
            "is:unread in:inbox",
            count=scan_max if scan_max is not None else settings.briefing_max_mails_items,
            lia_addresses=mailbox.lia_addresses,
        )
    return found.messages


async def fetch_mails(
    *,
    user: User,
    user_tz: ZoneInfo,
    language: str,
    exclude_commercial_mails: bool = False,
    qualify_items: bool = True,
) -> MailsData:
    """Fetch the unread inbox emails from the active provider.

    All providers normalize email shape to top-level from/subject/snippet/internalDate.
    The ``language`` argument is forwarded to ``format_email_item`` so received
    timestamps are rendered with the user's locale conventions.

    Unread is not unanswered (ADR-379): each listed mail says where it stands in its
    conversation, read through the one door while the mailbox is open. A routine's mail
    condition reads the same page of the inbox through ``awaited_mail``.
    """
    async with open_person_mailbox(user.id) as mailbox:
        full_messages = await _unread_inbox(
            mailbox,
            # A bulletin looks further than it tells, to leave the commercial mail out: as
            # many messages as one request to a mailbox may answer.
            scan_max=(
                max(settings.briefing_max_mails_items, settings.api_max_items_per_request)
                if exclude_commercial_mails
                else None
            ),
        )
        eligible = (
            [m for m in full_messages if not commercial_mail(m)]
            if exclude_commercial_mails
            else full_messages
        )
        listed = eligible[: settings.briefing_max_mails_items]
        await attach_reply_states(
            mailbox.client,
            listed,
            lia_addresses=mailbox.lia_addresses,
            user_timezone=str(user_tz),
        )
        unread = await _inbox_unread(mailbox.client)
        binding = source_binding(mailbox.client)
        provider = getattr(mailbox.opened.connector_type, "value", "")

    selected = await classify_briefing_items(
        listed,
        kind="email",
        user_id=user.id,
        provider=provider,
        binding=binding if qualify_items else "",
        timezone=str(user_tz),
    )
    items = [format_email_item(m, user_tz, language) for m in selected]
    return MailsData(items=items, total_unread_today=unread)


async def _inbox_unread(client: Any) -> int | None:
    """The inbox's exact unread figure, or None when the mailbox could not tell.

    The listing is a PAGE (``briefing_max_mails_items``, under the agents'
    per-request ceiling): its length was shown as the count and under-reported
    every inbox holding more (ADR-185 amendment 2026-11-15: a count is exact, or
    it does not exist). The mailbox's own figure is read, the roles alone
    (``folders_max=0``: no label listed, no folder walked).
    """
    reader = getattr(client, "unread_counts", None)
    if reader is None:
        return None
    try:
        counts = await reader(0)
    except _READ_FAILURES as exc:
        logger.debug("briefing_inbox_unread_unknown", error_type=type(exc).__name__)
        return None
    figure = counts.roles.get("inbox")
    return figure if isinstance(figure, int) else None


async def _unread_inbox(
    mailbox: PersonMailbox, *, scan_max: int | None = None
) -> list[dict[str, Any]]:
    """The inbox's unread for a model: a mail the person wrote says so (ADR-412)."""
    messages = await search_unread_inbox(mailbox, scan_max=scan_max)
    attach_mail_authorship(messages, await load_owner_identity(mailbox.user_id))
    return messages


# =============================================================================
# Birthdays (the active contacts provider: Google, Apple or Microsoft)
# =============================================================================

#: The card's source: the contacts category, whichever provider serves it.
_BIRTHDAYS_SOURCE = "contacts"


async def fetch_birthdays(
    *,
    user: User,
    user_tz: ZoneInfo,
    horizon_days: int | None = None,
    max_items: int | None = None,
) -> BirthdaysData:
    """Fetch upcoming birthdays via the shared connectors fetch (P7).

    ``horizon_days`` and ``max_items`` default to the card's own settings; a
    routine watching birthdays reads its own window (ADR-322 amendment
    2026-12-04), which may be shorter than the card's — down to the day itself.

    The book read + computation live in ``connectors.birthdays`` so the
    heartbeat can reuse them without a briefing import cycle. This wrapper
    only translates the neutral outcomes into the briefing section-status
    contract (NOT_CONFIGURED / ERROR exceptions): an active provider whose
    credentials cannot be read asks to reconnect (as the mails card does),
    exhausted retries are classified on the error they last met.

    Cache TTL = seconds until next local midnight (computed by the service
    layer). The contact list is quasi-static, but `days_until` on each
    BirthdayItem is pre-computed against `today` — caching it for several
    days would freeze yesterday's "1 day" into today's display. Expiring at
    local midnight keeps the relative-day arithmetic correct without any
    manual refresh. Force-refresh rebuilds the cache immediately.
    """
    from src.domains.connectors.birthdays import (
        BirthdayFetchError,
        fetch_upcoming_birthdays,
    )

    try:
        items = await fetch_upcoming_birthdays(
            user.id,
            user_tz,
            horizon_days=(
                settings.briefing_max_birthdays_horizon_days
                if horizon_days is None
                else horizon_days
            ),
            max_items=max_items or settings.briefing_max_birthdays_items,
        )
    except BirthdayFetchError as exc:
        if exc.reason == "no_credentials":
            raise ConnectorAccessError(
                _BIRTHDAYS_SOURCE, ERROR_CODE_CONNECTOR_OAUTH_EXPIRED, exc.detail
            ) from exc
        # Classify from the ORIGINAL exception (__cause__, or what exhausted
        # retries last met) so the section status keeps its granularity
        # (401/429/network).
        original = exc.__cause__ if isinstance(exc.__cause__, Exception) else exc
        cause = getattr(original, "last_error", None) or original
        raise ConnectorAccessError(
            _BIRTHDAYS_SOURCE, _classify_http_error(cause), exc.detail
        ) from exc

    if items is None:
        raise ConnectorNotConfiguredError(_BIRTHDAYS_SOURCE)

    return BirthdaysData(items=items)


# =============================================================================
# Reminders (always available — local DB)
# =============================================================================


async def fetch_reminders(
    *,
    user_id: UUID,
    user_tz: ZoneInfo,
    language: str | None = None,
) -> RemindersData:
    """Fetch active (pending) reminders for the user.

    Always succeeds — this fetcher does not raise ConnectorNotConfiguredError.
    The card is always visible (empty state when no reminder).

    The user's `language` drives the date / "tomorrow" formatting in
    `format_reminder_item` so a French user sees ``08:00 24/04/2026`` /
    ``08:00 demain`` rather than the English defaults.
    """
    async with get_db_context() as db:
        service = ReminderService(db)
        pending = await service.list_pending_for_user(user_id)
    items = [
        format_reminder_item(r, user_tz, language)
        for r in pending[: settings.briefing_max_reminders_items]
    ]
    return RemindersData(items=items)


# =============================================================================
# Health metrics (masked when no fresh data — by design)
# =============================================================================


async def fetch_health(*, user: User) -> HealthData:
    """Fetch today's value + 14-day rolling average per health kind.

    For each registered kind (steps, heart_rate):
    - ``compute_kind_summary`` (default time_min = the person's midnight)
      → today's aggregate (SUM for steps, overlaps fused; AVG for heart_rate)
    - ``compute_kind_daily_breakdown(days=14)`` → list of local-day values
      → averaged to produce the per-day mean over the rolling window

    Sequential calls (no asyncio.gather): SQLAlchemy AsyncSession is not
    concurrent-safe, and each call is a fast local DB query.
    """
    from src.core.config import settings as app_settings
    from src.domains.health_metrics.kinds import HEALTH_KINDS

    if not getattr(app_settings, "health_metrics_enabled", False):
        raise ConnectorNotConfiguredError("health")
    if not getattr(user, HEALTH_METRICS_USER_TOGGLE_ATTR, False):
        raise ConnectorNotConfiguredError("health")

    async with get_db_context() as db:
        service = HealthMetricsService(db)
        # Sequential — same session, no concurrent ops allowed.
        per_kind_data: list[tuple[str, dict[str, Any], list[dict[str, Any]]]] = []
        zone = resolve_user_timezone(user)
        for kind in HEALTH_KINDS:
            today_summary = await service.compute_kind_summary(user.id, kind, zone=zone)
            window_breakdown = await service.compute_kind_daily_breakdown(
                user.id, kind, days=settings.briefing_health_window_days, zone=zone
            )
            per_kind_data.append((kind, today_summary, window_breakdown))

    items = []
    for kind, today_summary, breakdown in per_kind_data:
        if kind not in ("steps", "heart_rate"):
            continue
        value_today = extract_today_value_from_summary(today_summary, kind=kind)
        avg_window, days_count = daily_average_from_breakdown(
            breakdown, window_days=settings.briefing_health_window_days
        )
        # Skip the kind only when BOTH values are missing (no data anywhere).
        if value_today is None and avg_window is None:
            continue
        spec = HEALTH_KINDS[kind]
        items.append(
            make_health_summary_item(
                kind=kind,
                value_today=value_today,
                value_avg_window=avg_window,
                unit=spec.unit,
                window_days=settings.briefing_health_window_days,
                days_with_data=days_count,
            )
        )

    if not items:
        raise ConnectorNotConfiguredError("health")
    return HealthData(items=items)


# =============================================================================
# Tasks & documents (the active tasks provider, the account's drive — P15)
# =============================================================================

#: A provider that could not be reached: what a card answers with a classified access error.
_TRANSPORT_FAILURES: tuple[type[Exception], ...] = (
    TimeoutError,
    httpx.HTTPError,
    MaxRetriesExceededError,
)
#: What one read among several may fail on while the card keeps the rest.
_READ_FAILURES: tuple[type[Exception], ...] = (*_TRANSPORT_FAILURES, ConnectorAPIError)


async def fetch_tasks(*, user: User, user_tz: ZoneInfo, whole_page: bool = False) -> TasksData:
    """Fetch strictly pending/overdue tasks of EVERY list of the active tasks provider.

    Scope (2026-07-22 arbitration, its window read on the person's days since
    2026-12-02): open items only, overdue (unbounded past) + due today + due
    within the next ``briefing_tasks_horizon_days`` days; undated tasks are
    outside the card's temporal scope. The provider is asked a wider bound and
    ``tasks_card.in_window`` decides (``tasks_card`` says why).
    ``days_until_due`` renders client-side.

    Every list is read (owner, 2026-11-10), a few at a time through the one
    walk (``connectors/clients/task_lists``), page after page up to
    ``BRIEFING_TASKS_PAGES_MAX`` (a reader of a window drains its pages,
    ADR-185 amendment 2026-11-15), and assembled by ``tasks_card``: each task
    names its own list by its real id, where the Tools open it. A list that
    fails, or holds more than its pages, leaves the others on the card, which
    then says it is partial; with nothing left to show the failure is the
    card's, « nothing to do » never being told on a list nobody read (ADR-303).

    The card shows every task of today and of the coming days, and the late
    ones up to ``briefing_max_tasks_items`` (owner, 2026-12-02: the week was
    cut whenever that many tasks were late); ``overdue_count`` counts every
    late one read. ``whole_page`` keeps every task of the window instead: a
    task routine (ADR-322) waits for the NEWEST overdue task, which the card's
    oldest-first cut drops as soon as the person has that many older ones.

    Raises:
        ConnectorNotConfiguredError: if no active tasks connector.
        ConnectorAccessError: on credential or HTTP failure.
    """
    from src.domains.connectors.active_client import ActiveClient, open_active_client

    today = datetime.now(user_tz).date()
    horizon = settings.briefing_tasks_horizon_days
    # Same door as the heartbeat: provider and credentials in one short
    # session; nothing held while Tasks answers.
    async with open_active_client("tasks", user.id) as opened:
        if not isinstance(opened, ActiveClient):
            raise ConnectorNotConfiguredError("tasks")
        listing = TaskListing(
            max_results=settings.api_max_items_per_request,
            pages_max=BRIEFING_TASKS_PAGES_MAX,
            due_max=provider_due_max(today, horizon),
        )
        try:
            every = await read_every_task_list(
                opened.client,
                listing,
                lists_max=TASK_LISTS_READ_MAX,
                failures=_READ_FAILURES,
            )
        except _TRANSPORT_FAILURES as exc:
            raise _tasks_access_error(exc) from exc

    items = [
        item
        for item in card_items(every.tasks(), today=today, zone=user_tz)
        if in_window(item, horizon)
    ]
    failure = every.first_failure
    if failure is not None and not items:
        _raise_tasks_failure(failure)
    overdue_count = sum(1 for item in items if item.overdue)
    if not whole_page:
        items = card_rows(items, overdue_max=settings.briefing_max_tasks_items)
    return TasksData(
        items=items, overdue_count=overdue_count, partial=every.partial, horizon_days=horizon
    )


def _raise_tasks_failure(failure: Exception) -> NoReturn:
    """The card's failure when no list gave anything: a provider's refusal stays what it is."""
    if isinstance(failure, ConnectorAPIError):
        raise failure
    raise _tasks_access_error(failure) from failure


def _tasks_access_error(exc: Exception) -> ConnectorAccessError:
    """The classified access error a transport failure of the tasks provider amounts to."""
    cause = getattr(exc, "last_error", None) or exc
    return ConnectorAccessError("tasks", _classify_http_error(cause), str(exc))


async def _document_path(client: Any, file: dict[str, Any], known: dict[str, Any]) -> str | None:
    """Where a file lives; a path that cannot be read leaves the file on the card."""
    try:
        path: str | None = await client.folder_path(file, known)
        return path
    except _READ_FAILURES as exc:
        logger.debug("briefing_document_path_unreadable", error_type=type(exc).__name__)
        return None


async def fetch_documents(
    *, user: User, user_tz: ZoneInfo, language: str | None = None
) -> DocumentsData:
    """Fetch the most recently modified files of the account's drive.

    Google Drive or OneDrive, whichever the account connected: the shared door
    reads it in a session of its own, closed before the provider is called
    (ADR-304). ``modified_local`` is pre-formatted with the profile timezone +
    language (reminders doctrine).

    Raises:
        ConnectorNotConfiguredError: if no drive is connected.
        ConnectorAccessError: on HTTP/network failure.
    """
    from src.domains.briefing.formatters import _format_trigger_at_local
    from src.domains.connectors.active_client import ActiveClient, open_active_client

    async with open_active_client("files", user.id) as opened:
        if not isinstance(opened, ActiveClient):
            raise ConnectorNotConfiguredError("drive")
        try:
            result = await opened.client.recent_files(settings.briefing_max_documents_items)
        except _TRANSPORT_FAILURES as exc:
            cause = getattr(exc, "last_error", None) or exc
            raise ConnectorAccessError("drive", _classify_http_error(cause), str(exc)) from exc
        files = (result.get("files", []) or [])[: settings.briefing_max_documents_items]
        known: dict[str, Any] = {}
        paths = [await _document_path(opened.client, file, known) for file in files]

    items: list[DocumentItem] = []
    for f, path in zip(files, paths, strict=True):
        modified_local = "?"
        raw_modified = f.get("modifiedTime")
        if raw_modified:
            try:
                modified_dt = datetime.fromisoformat(str(raw_modified).replace("Z", "+00:00"))
                modified_local = _format_trigger_at_local(modified_dt, user_tz, language)
            except ValueError, TypeError:
                # Unparseable Drive timestamp — the '?' placeholder renders.
                logger.debug("briefing_document_modified_unparseable")
        file_id = f.get("id")
        items.append(
            DocumentItem(
                name=f.get("name") or "Untitled",
                modified_local=modified_local,
                web_view_link=f.get("webViewLink"),
                mime_type=f.get("mimeType"),
                id=str(file_id) if file_id else None,
                path=path,
            )
        )
    return DocumentsData(items=items, provider=opened.connector_type.value)


# =============================================================================
# For you (open loops + automations digest — P15, interdomain Lot 4)
# =============================================================================


def _soonest_upcoming(
    actions: Sequence[ScheduledAction], now: datetime
) -> tuple[ScheduledAction, datetime] | None:
    """The next routine to fire, with the instant it fires at.

    The instant travels WITH the row rather than being read back from it:
    ``next_trigger_at`` is nullable since the recurrence rework (NULL = the
    series is over), and a filter narrows a VALUE, never an attribute — so
    ``min(..., key=lambda a: a.next_trigger_at)`` would still be typed
    ``datetime | None`` and would compare against None on an unlucky row.

    A condition routine never counts (ADR-322): its trigger is the system's next
    CHECK, minutes away, and « next automation in 6 min » would announce a run
    that only happens if the awaited fact does.

    Args:
        actions: The account's routines, paused ones included.
        now: Reference instant (UTC).

    Returns:
        The soonest enabled scheduled routine and its instant, or ``None`` when
        none is armed.
    """
    from src.domains.scheduled_actions.models import TriggerKind

    dated = [
        (action, action.next_trigger_at)
        for action in actions
        if action.is_enabled
        # Only a schedule announces a run: a condition's trigger is a check, a
        # webhook routine's a look at its calls (ADR-322, ADR-386).
        and action.trigger_kind == TriggerKind.TIME.value
        and action.next_trigger_at is not None
        and action.next_trigger_at >= now
    ]
    return min(dated, key=lambda pair: pair[1]) if dated else None


async def fetch_for_you(
    *, user_id: UUID, user_tz: ZoneInfo, language: str | None = None
) -> ForYouData:
    """Aggregate the LLM-free « For you » card (P15).

    - Open loops (ADR-139): top OPEN loops, earliest deadline first. Gated by
      ``OPEN_LOOPS_ENABLED`` — when off the sub-block is simply empty.
    - Automations digest (ADR-140): executions in the last 24 h + the next
      upcoming enabled automation, whose ``next_trigger_local`` is
      pre-formatted here (``language`` drives the "tomorrow"/date wording,
      same doctrine as the reminders card).

    Own DB session (briefing pattern). Never raises for the loops sub-block
    beyond the shared session errors — the card is a composition of local
    tables (fast, no external connector).
    """
    now = datetime.now(UTC)
    loops: list[ForYouLoopItem] = []
    recent: list[ForYouAutomationItem] = []
    next_automation: ForYouAutomationItem | None = None

    async with get_db_context() as db:
        if settings.open_loops_enabled:
            from src.domains.open_loops.repository import OpenLoopRepository

            open_rows = await OpenLoopRepository(db).list_open_for_user(
                user_id, limit=settings.briefing_max_open_loops_items
            )
            loops = [
                ForYouLoopItem(
                    id=str(row.id),
                    subject=row.subject,
                    counterparty=row.counterparty,
                    direction=row.direction,
                    due_hint=row.due_hint,
                    days_open=max(0, (now - row.created_at).days),
                )
                for row in open_rows
            ]

        from src.domains.scheduled_actions.service import ScheduledActionService

        actions = await ScheduledActionService(db).list_for_user(user_id)

    day_ago = now - timedelta(hours=24)
    recent = [
        ForYouAutomationItem(id=str(a.id), title=a.title, executed_at=a.last_executed_at)
        for a in actions
        if a.last_executed_at is not None and a.last_executed_at >= day_ago
    ]
    soonest = _soonest_upcoming(actions, now)
    if soonest is not None:
        from src.domains.briefing.formatters import _format_trigger_at_local

        action, soonest_at = soonest
        next_automation = ForYouAutomationItem(
            id=str(action.id),
            title=action.title,
            next_trigger_at=soonest_at,
            next_trigger_local=_format_trigger_at_local(soonest_at, user_tz, language),
        )

    return ForYouData(
        open_loops=loops,
        recent_automations=recent,
        next_automation=next_automation,
    )

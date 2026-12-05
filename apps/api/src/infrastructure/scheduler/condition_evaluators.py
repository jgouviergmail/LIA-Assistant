"""Condition evaluators for CONDITION-kind routines (N-07, ADR-322).

Lives in the scheduler INFRA on purpose: evaluation reads through the briefing
fetchers, and ``briefing.fetchers`` already imports the scheduled_actions
domain for the For-you card — an import from the domain side would close a
domain↔domain cycle. The domain owns the VOCABULARY (``CONDITION_TYPES``), the
API contract (``ConditionConfig``), the clock (``trigger.py``) and the ledger
(``condition_ledger.py``); this module owns the reading.

Contract of an evaluator: ``(user, params) -> ConditionVerdict``, a list of
FACTS. A fact is keyed by what it IS — a message id, a task id and its due
date, an event id and its start, a file id, a forecast's kind and day, a line
of a watched page by what it says (ADR-387), an article, an SMS, a ticket and
why it needs the person, a measure's level and its day, a birthday and its
year — never by how the briefing DISPLAYS it: « 09:00 tomorrow » becomes
« 09:00 » at midnight, and a key built on it announced the same event twice.
Each key is hashed, so the ledger stores no title, subject or address. An
evaluator may raise; the wrapper decides what a failure means.

The records LIA keeps itself (its News, the SMS it received, the health
measures, the workboard) and the contact book are read the same way (ADR-322
amendment 2026-12-04): through the door their own feature reads them by, which
holds every gate — a capability switched off, a consent not given, a feature
the person never set up — and answers « not configured » for each.

What this module used to claim and did not do: « their Redis caches bound the
provider-API cost ». Only the Gmail search is cached; every other source is a
live read. That is why a check is now paced by the system (``trigger.py``) and
never faster than the one cache there is.

:func:`evaluate_condition` wraps every read the same way (ADR-322):

- **accounted** — a weather check on the Google provider is two billed calls on
  the deployment's key, and they were dropped in silence out of any turn; the
  read now runs under the routine's own ``TrackingContext``;
- **recorded** — the person's mailbox, tasks, calendar or Drive opened by a
  check is a consultation (surface ``routine_condition``), filed as ``failed``
  when the source refused and not at all when nothing was there to open;
- **never raising** — an unreadable source is an ERROR named on the verdict
  (``not_configured`` / ``unavailable``), never « the condition is not met ».
  A source that failed is logged by its own code (``SOURCE_FAILURES``); any
  other exception is a defect of the check, logged with its traceback.

Boot-time completeness (ADR-085): the registries are asserted against
``CONDITION_TYPES`` at import — the scheduler imports this module at boot, so a
missing evaluator refuses to boot instead of dying invisibly.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Iterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from time import perf_counter
from typing import TYPE_CHECKING, Any, Final
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.exc import SQLAlchemyError

from src.core.config import settings
from src.core.constants import (
    CONTACTS_BIRTHDAYS_DIRECTORY_MAX,
    ROUTINE_BOARD_WATCH_MAX_TICKETS,
    ROUTINE_WATCH_MAX_ITEMS,
)
from src.core.exceptions import AuthorizationError, ResourceConflictError
from src.core.i18n import normalize_language
from src.core.local_day import local_today
from src.core.time_utils import now_utc, resolve_user_timezone
from src.domains.briefing.constants import ERROR_CODE_INTERNAL
from src.domains.briefing.exceptions import ConnectorAccessError, ConnectorNotConfiguredError
from src.domains.briefing.forecast_alert import (
    ForecastAlertRule,
)
from src.domains.briefing.schemas import ForecastAlert, ForecastAlertKind
from src.domains.scheduled_actions.condition_ledger import ConditionCheckError
from src.domains.scheduled_actions.condition_schemas import WEATHER_CONDITION_KINDS
from src.domains.scheduled_actions.models import (
    CONDITION_TYPE_BIRTHDAY_UPCOMING,
    CONDITION_TYPE_CALENDAR_EVENT,
    CONDITION_TYPE_DOCUMENT_ADDED,
    CONDITION_TYPE_HEALTH_THRESHOLD,
    CONDITION_TYPE_MAIL_MATCH,
    CONDITION_TYPE_NEWS_MATCH,
    CONDITION_TYPE_PAGE_CHANGE,
    CONDITION_TYPE_SMS_RECEIVED,
    CONDITION_TYPE_TASK_OVERDUE,
    CONDITION_TYPE_TICKET_NEEDS_ME,
    CONDITION_TYPE_WEATHER_CHANGE,
    CONDITION_TYPES,
)
from src.domains.shared.consultation_sink import (
    collector_is_active,
    consultation_collector,
)
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.users.models import User
from src.infrastructure.proactive.tracking import out_of_turn_spend
from src.infrastructure.scheduler.page_reading import PageUnreadableError, page_note, read_page

if TYPE_CHECKING:
    from src.domains.workboard.summary_queries import TicketNeed

logger = structlog.get_logger(__name__)

#: calendar_event: the look-ahead window (hours) when the config omits it —
#: the default ``ConditionConfig`` publishes.
CALENDAR_CONDITION_DEFAULT_WITHIN_HOURS: Final[int] = 4

#: How many new facts the prompt note names; the rest are counted by the run.
CONDITION_NOTE_MAX_ITEMS: Final[int] = 5

#: The one source a weather routine reads, named in the note its run is given.
WEATHER_CONDITION_SOURCE: Final[str] = "Google Weather"

#: The consultation surface every check files under (``consultation_surfaces``).
CONSULTATION_SURFACE: Final[str] = "routine_condition"

#: How a source a check asked says it failed, each in a bounded ``error_code``:
#: the briefing readers wrap every transport and provider failure in
#: ``ConnectorAccessError``, a watched page says ``PageUnreadableError``
#: (ADR-387). Anything else an evaluator raises is a defect of the check itself,
#: logged with its traceback: from v6.0.0 every page read raised a ``TypeError``
#: (a plain client handed to a pinned request), logged like a refusal and shown
#: to the person as « the source did not answer » (found 2026-11-30).
SOURCE_FAILURES: Final[tuple[type[ConnectorAccessError], type[PageUnreadableError]]] = (
    ConnectorAccessError,
    PageUnreadableError,
)

#: The section of that surface each condition type opens.
CONDITION_SECTIONS: Final[Mapping[str, str]] = {
    CONDITION_TYPE_TASK_OVERDUE: "tasks",
    CONDITION_TYPE_WEATHER_CHANGE: "weather",
    CONDITION_TYPE_MAIL_MATCH: "mails",
    CONDITION_TYPE_DOCUMENT_ADDED: "documents",
    CONDITION_TYPE_CALENDAR_EVENT: "agenda",
    CONDITION_TYPE_PAGE_CHANGE: "page",
    CONDITION_TYPE_NEWS_MATCH: "news",
    CONDITION_TYPE_SMS_RECEIVED: "sms",
    CONDITION_TYPE_HEALTH_THRESHOLD: "health",
    CONDITION_TYPE_TICKET_NEEDS_ME: "workboard",
    CONDITION_TYPE_BIRTHDAY_UPCOMING: "birthdays",
}


@dataclass(frozen=True, slots=True)
class ConditionFact:
    """One thing that makes a condition hold."""

    key: str
    """Stable, hashed identity of the thing — the ledger's unit of novelty."""

    label: str
    """Its raw name for the prompt note (never localized here — the pipeline
    phrases around it in the person's language)."""


@dataclass(frozen=True, slots=True)
class ConditionVerdict:
    """What one check found."""

    facts: tuple[ConditionFact, ...] = ()
    """Every fact that holds right now, new or already seen."""

    note_prefix: str = ""
    """What the note calls these facts, e.g. ``"Matching mails: "``."""

    error: ConditionCheckError | None = None
    """Why the source could not be read; ``None`` when it answered."""

    source_url: str | None = None
    """Where the facts were read when they are another site's words — a watched
    page (ADR-387): the note shows them wrapped as such, every new line."""

    unread: int = 0
    """How many more facts the source holds past the ones read — the lines of a
    watched page beyond its bound: the note says so, a cut is never silent."""

    @property
    def met(self) -> bool:
        """Whether anything holds right now."""
        return bool(self.facts)

    @property
    def keys(self) -> list[str]:
        """Every fact's key, in the source's order."""
        return [fact.key for fact in self.facts]

    def note_for(self, keys: Collection[str], *, first: bool = False) -> str | None:
        """The prompt's context, naming the given facts only.

        Args:
            keys: The facts the run is for — the new ones.
            first: Whether nothing from the source was reported yet; read for a
                watched page alone, whose first report has nothing to compare.

        Returns:
            One factual line — or, for a watched page, its new lines wrapped as
            another site's words; ``None`` when none of them is here.
        """
        labels = [fact.label for fact in self.facts if fact.key in keys]
        if not labels:
            return None
        if self.source_url is not None:
            return page_note(
                self.source_url,
                labels,
                first=first,
                watched=len(self.facts),
                unwatched=self.unread,
            )
        return self.note_prefix + ", ".join(labels[:CONDITION_NOTE_MAX_ITEMS])


def _key(*parts: object) -> str:
    """Stable short hash of a fact's identity."""
    joined = "\x1f".join(str(part) for part in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _user_tz(user: User) -> ZoneInfo:
    """Delegates to the shared helper — this was the THIRD identical copy."""
    return resolve_user_timezone(user)


def _contains(haystack: str | None, needle: str) -> bool:
    return haystack is not None and needle.casefold() in haystack.casefold()


async def _eval_task_overdue(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each overdue task is a fact, keyed by the task AND its due date.

    The due date belongs to the fact: a task pushed back and overdue again is a
    lateness the person has not been told about, while a task staying overdue
    keeps its key as its « days until due » moves.
    """
    from src.domains.briefing.fetchers import fetch_tasks

    data = await fetch_tasks(user=user, user_tz=_user_tz(user), whole_page=True)
    facts = tuple(
        ConditionFact(key=_key("task", task.id or task.title, task.due_date_iso), label=task.title)
        for task in data.items
        if task.overdue
    )
    return ConditionVerdict(facts=facts, note_prefix="Overdue tasks: ")


def _weather_rule(params: Mapping[str, Any]) -> ForecastAlertRule:
    """The rule a weather routine fires on: its kinds, the published horizon and floor.

    No selection (or one of a shape no writer produces) watches every kind; a
    stored kind this release does not know is dropped, never read as « every
    kind »: a selection of unknown kinds watches nothing.
    """
    stored = params.get("kinds")
    watched = set(stored) if isinstance(stored, list) and stored else WEATHER_CONDITION_KINDS
    return ForecastAlertRule(
        horizon=timedelta(hours=settings.scheduled_actions_weather_horizon_hours),
        kinds=frozenset(kind for kind in ForecastAlertKind if kind.value in watched),
        min_precipitation_percent=settings.scheduled_actions_weather_min_precipitation_percent,
    )


def _weather_label(alert: ForecastAlert, tz: ZoneInfo) -> str:
    """The fact as the run reads it: kind, local hour AND day, zone, chance, source.

    « rain expected around 20:00 » alone let a run look at today's 20:00 and
    answer that nothing was changing.
    """
    at = (alert.starts_at or now_utc()).astimezone(tz)
    chance = (
        f", {alert.precipitation_percent}% chance of precipitation"
        if alert.precipitation_percent is not None
        else ""
    )
    return (
        f"{alert.kind.value} expected around {alert.time} on {at.date().isoformat()} "
        f"({tz.key}){chance} (source: {WEATHER_CONDITION_SOURCE})"
    )


async def _eval_weather_change(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """The coming change of a watched kind, from Google Weather — one fact per kind and DAY.

    Always the instance's Google Weather, within the published horizon, above
    the published probability (ADR-322 amendment 2026-09-29). Keyed on the
    local day of the change: a forecast moving from 15:00 to 16:00 is the same
    rain, tomorrow's rain at the same hour is not.
    """
    from src.domains.briefing.weather_fetchers import fetch_forecast_alert

    tz = _user_tz(user)
    rule = _weather_rule(params)
    alert = await fetch_forecast_alert(
        user=user,
        user_tz=tz,
        language=normalize_language(user.language),
        now=now_utc(),
        rule=rule,
    )
    if alert is None or alert.kind not in rule.kinds:
        return ConditionVerdict(note_prefix="Weather alert: ")
    day = (alert.starts_at or now_utc()).astimezone(tz).date()
    fact = ConditionFact(
        key=_key("weather", alert.kind.value, day.isoformat()),
        label=_weather_label(alert, tz),
    )
    return ConditionVerdict(facts=(fact,), note_prefix="Weather alert: ")


async def _eval_mail_match(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each unread inbox mail whose subject or sender contains the query."""
    from src.domains.briefing.fetchers import fetch_mails

    query = str(params.get("query") or "").strip()
    if not query:  # defensive — the API schema already refuses this
        return ConditionVerdict(note_prefix="Matching mails: ")
    data = await fetch_mails(
        user=user,
        user_tz=_user_tz(user),
        language=normalize_language(user.language),
        qualify_items=False,
        # A watch is told that a mail ARRIVED, answered since or not: nothing to situate.
        situate_items=False,
    )
    facts = tuple(
        # With no id, the sender and the subject — never ``received_local``,
        # which reads « yesterday 09:12 » the next day.
        ConditionFact(
            key=_key("mail", mail.id or f"{mail.sender_email}|{mail.subject}"),
            label=mail.subject,
        )
        for mail in data.items
        if _contains(mail.subject, query)
        or _contains(mail.sender_name, query)
        or _contains(mail.sender_email, query)
    )
    return ConditionVerdict(facts=facts, note_prefix="Matching mails: ")


async def _eval_document_added(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each recently modified Drive file, keyed by its id alone.

    Never by its modification time: a document being edited would otherwise
    be announced at every check while someone types in it.
    """
    from src.domains.briefing.fetchers import fetch_documents

    data = await fetch_documents(
        user=user, user_tz=_user_tz(user), language=normalize_language(user.language)
    )
    facts = tuple(
        ConditionFact(key=_key("document", doc.id or doc.name), label=doc.name)
        for doc in data.items
    )
    return ConditionVerdict(facts=facts, note_prefix="Recent documents: ")


async def _eval_calendar_event(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each (optionally matching) event starting within the published window.

    The window is ``within_hours`` — enforced by the read itself since
    ADR-322; it used to be published and ignored, the fetcher's own 24 hours
    applying. An event that already started is not « coming up ».
    """
    from src.domains.briefing.fetchers import fetch_agenda

    query = str(params.get("query") or "").strip()
    within = int(params.get("within_hours") or CALENDAR_CONDITION_DEFAULT_WITHIN_HOURS)
    data = await fetch_agenda(
        user=user,
        user_tz=_user_tz(user),
        language=normalize_language(user.language),
        lookahead_hours=within,
        qualify_items=False,
    )
    now = now_utc()
    horizon = now + timedelta(hours=within)
    facts = tuple(
        # Keyed on the start INSTANT, never on ``start_local``, which rewrites
        # itself at midnight: a rescheduled event is a new fact, a reworded
        # one is not.
        ConditionFact(
            key=_key("event", event.id or event.title, _instant(event.start_at)),
            label=f"{event.title} ({event.start_local})",
        )
        for event in data.events
        if (not query or _contains(event.title, query))
        and (event.start_at is None or now < event.start_at <= horizon)
    )
    return ConditionVerdict(facts=facts, note_prefix="Upcoming events: ")


def _instant(value: datetime | None) -> str | None:
    """An instant as its ISO spelling, for a key."""
    return value.isoformat() if value is not None else None


async def _eval_page_change(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each line of a watched public page, keyed by what it says (ADR-387).

    Read with no model and as nobody in particular: a public page reads the
    same for anyone. Only the lines both of the check's readings show are facts
    (``read_page``): a line drawn anew for each request is never news. A line
    that leaves and comes back is news again — the routine's ledger is a
    snapshot (``SNAPSHOT_CONDITION_TYPES``).
    """
    contains = params.get("contains")
    reading = await read_page(
        str(params.get("url") or ""), contains=str(contains) if contains else None
    )
    facts = tuple(ConditionFact(key=_key("page", line), label=line) for line in reading.lines)
    return ConditionVerdict(
        facts=facts, source_url=reading.url, unread=reading.total - len(reading.lines)
    )


async def _eval_news_match(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each article LIA keeps for the person's News whose title or preview holds the query.

    A read of retained records, the newest first. An article not yet prepared in the
    person's language is matched once it is.
    """
    from src.domains.briefing.news_card import fetch_news_matches

    note = "New articles: "
    query = str(params.get("query") or "").strip()
    if not query:  # defensive — the API schema already refuses this
        return ConditionVerdict(note_prefix=note)
    page = await fetch_news_matches(
        user_id=user.id,
        language=normalize_language(user.language),
        search=query,
        limit=ROUTINE_WATCH_MAX_ITEMS,
    )
    facts = tuple(
        ConditionFact(key=_key("news", item.id), label=item.title or item.source_label)
        for item in page.items
    )
    return ConditionVerdict(facts=facts, note_prefix=note)


#: How the SMS door says it could not be read this once — the list its two other
#: callers already give up on (``briefing/sms_context``, ``heartbeat/sms_context``): an SMS
#: arriving while they are read, the directory or the store not answering in time.
_SMS_READ_FAILURES: Final = (ResourceConflictError, TimeoutError, SQLAlchemyError, OSError)


async def _eval_sms_received(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each SMS received inside the window LIA publishes, from or about what was asked.

    Read through the door a model source reads SMS by: it asks the person's consent to
    the assistant reading them, and without it nothing was opened. The filter is judged
    behind that door, on the whole text; the fact's name is its sender, and the words
    stay in the store for the run to read through its own tools.
    """
    from src.domains.sms.summary import read_sms_signal

    if not settings.sms_enabled:
        raise ConnectorNotConfiguredError("sms")
    query = str(params.get("query") or "").strip()
    try:
        # Naming a sender may ask the contact book: bounded as every reader of this door.
        async with asyncio.timeout(settings.sms_identity_timeout_seconds):
            signal = await read_sms_signal(
                user.id, limit=ROUTINE_WATCH_MAX_ITEMS, matching=query or None
            )
    except AuthorizationError as error:
        raise ConnectorNotConfiguredError("sms") from error
    except _SMS_READ_FAILURES as error:
        # Nothing is lost: the next check reads the same window again.
        raise ConnectorAccessError("sms", ERROR_CODE_INTERNAL, type(error).__name__) from error
    facts = tuple(
        ConditionFact(key=_key("sms", message.id), label=message.display_name or message.sender)
        for message in signal.messages
    )
    return ConditionVerdict(facts=facts, note_prefix="New SMS from: ")


def _reached(today: float, direction: str, level: float) -> bool:
    """Whether today's value stands at or past the level, the way the person asked."""
    return today >= level if direction == "above" else today <= level


def _plain(number: float) -> str:
    """A number as a person writes it: every digit, no exponent, no idle decimal."""
    return f"{number:f}".rstrip("0").rstrip(".")


async def _eval_health_threshold(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Today's value of a measure at or past the level the person set — one fact a day.

    The day is the person's: a level reached today is told once, and again tomorrow
    if tomorrow reaches it too.
    """
    from src.domains.briefing.fetchers import fetch_health

    note = "Health measure: "
    metric, direction = str(params.get("metric") or ""), str(params.get("direction") or "")
    level = params.get("value")
    # The day BEFORE the read: across midnight, a value filed under the day that just
    # ended is told twice at worst, where the other order would spend the new day's key.
    day = local_today(now_utc(), _user_tz(user))
    data = await fetch_health(user=user)
    measure = next((item for item in data.items if item.kind == metric), None)
    if (
        measure is None
        or measure.value_today is None
        or not isinstance(level, int | float)
        or not _reached(measure.value_today, direction, level)
    ):
        return ConditionVerdict(note_prefix=note)
    fact = ConditionFact(
        key=_key("health", metric, direction, _plain(level), day.isoformat()),
        label=(
            f"{metric} is {_plain(measure.value_today)} {measure.unit} today "
            f"({day.isoformat()}), {direction} the level of {_plain(level)}"
        ),
    )
    return ConditionVerdict(facts=(fact,), note_prefix=note)


def _ticket_facts(need: TicketNeed, tz: ZoneInfo) -> Iterator[ConditionFact]:
    """The one or two reasons a ticket needs the person, each a fact of its own.

    Two facts and not one keyed on the ticket's state: a late ticket LIA then asks a
    question about has a NEW need, and the one it had stays told once it is answered.
    """
    if need.waiting:
        yield ConditionFact(
            key=_key("ticket", need.ticket_id, "waiting"), label=f"{need.title} (waiting on you)"
        )
    if need.late and need.due_at is not None:
        due = need.due_at.astimezone(tz).date().isoformat()
        yield ConditionFact(
            key=_key("ticket", need.ticket_id, "late"), label=f"{need.title} (late since {due})"
        )


async def _eval_ticket_needs_me(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each reason a workboard ticket needs the person: it waits on them, or it is late.

    The board as it stands — the ledger is a snapshot (``SNAPSHOT_CONDITION_TYPES``): a
    need that stays is told once, one that was met and comes back is told again.
    """
    from src.domains.briefing.workboard_card import fetch_board_needs

    needs = await fetch_board_needs(user_id=user.id, limit=ROUTINE_BOARD_WATCH_MAX_TICKETS)
    tz = _user_tz(user)
    facts = tuple(fact for need in needs for fact in _ticket_facts(need, tz))
    return ConditionVerdict(facts=facts, note_prefix="Tickets needing you: ")


def _birthday_label(name: str, days_until: int, on: date) -> str:
    """A birthday as the run reads it: who, how soon, and the day itself."""
    when = "today" if days_until == 0 else f"in {days_until} day(s)"
    return f"{name} ({when}, {on.isoformat()})"


async def _eval_birthday_upcoming(user: User, params: dict[str, Any]) -> ConditionVerdict:
    """Each contact whose birthday falls within the days the person chose.

    Keyed by the contact, the day of the year they were born on and the YEAR of the
    birthday coming: it is told once when it enters the window, and again next year.
    The whole window is read — the book's own bound, never a page of it.
    """
    from src.domains.briefing.fetchers import fetch_birthdays

    within = int(params.get("within_days") or 0)
    tz = _user_tz(user)
    data = await fetch_birthdays(
        user=user, user_tz=tz, horizon_days=within, max_items=CONTACTS_BIRTHDAYS_DIRECTORY_MAX
    )
    today = local_today(now_utc(), tz)
    facts = tuple(
        ConditionFact(
            # ``date_iso`` ends on the month and day whether or not the year is known.
            key=_key("birthday", item.contact_id or item.contact_name, item.date_iso[-5:], on.year),
            label=_birthday_label(item.contact_name, item.days_until, on),
        )
        for item in data.items
        if item.days_until <= within
        for on in (today + timedelta(days=item.days_until),)
    )
    return ConditionVerdict(facts=facts, note_prefix="Birthdays: ")


ConditionEvaluator = Callable[[User, dict[str, Any]], Awaitable[ConditionVerdict]]

CONDITION_EVALUATORS: dict[str, ConditionEvaluator] = {
    CONDITION_TYPE_TASK_OVERDUE: _eval_task_overdue,
    CONDITION_TYPE_WEATHER_CHANGE: _eval_weather_change,
    CONDITION_TYPE_MAIL_MATCH: _eval_mail_match,
    CONDITION_TYPE_DOCUMENT_ADDED: _eval_document_added,
    CONDITION_TYPE_CALENDAR_EVENT: _eval_calendar_event,
    CONDITION_TYPE_PAGE_CHANGE: _eval_page_change,
    CONDITION_TYPE_NEWS_MATCH: _eval_news_match,
    CONDITION_TYPE_SMS_RECEIVED: _eval_sms_received,
    CONDITION_TYPE_HEALTH_THRESHOLD: _eval_health_threshold,
    CONDITION_TYPE_TICKET_NEEDS_ME: _eval_ticket_needs_me,
    CONDITION_TYPE_BIRTHDAY_UPCOMING: _eval_birthday_upcoming,
}

# Boot-time completeness (ADR-085): a condition type without an evaluator or a
# section refuses to boot — silent fallbacks are how features die invisibly.
for _registry_name, _registry in (
    ("evaluator", CONDITION_EVALUATORS),
    ("consultation section", CONDITION_SECTIONS),
):
    _missing = CONDITION_TYPES - _registry.keys()
    _extra = _registry.keys() - CONDITION_TYPES
    if _missing or _extra:  # pragma: no cover — the guard test pins both sides
        raise RuntimeError(
            f"Condition {_registry_name} registry incomplete: missing={sorted(_missing)}, "
            f"unknown={sorted(_extra)}"
        )


@asynccontextmanager
async def _on_the_record(user: User, run_id: str, session_id: str) -> AsyncIterator[None]:
    """The accounting and the consultation register a check reads under.

    The collector is the routine's own unless a run already collects: the
    register only keeps what a published collector gathers.
    """
    async with out_of_turn_spend(run_id, user.id, session_id):
        if collector_is_active():
            yield
            return
        async with consultation_collector(run_id):
            yield


async def evaluate_condition(
    user: User,
    condition_config: Mapping[str, Any],
    *,
    run_id: str,
    session_id: str,
) -> ConditionVerdict:
    """Check a routine's condition, on the record. NEVER raises.

    Args:
        user: The routine's owner (ORM row — the fetchers read its location).
        condition_config: The stored condition.
        run_id: The check's correlation key — what its spend and its
            consultations are filed under.
        session_id: The routine's session label, shared with its runs.

    Returns:
        The facts, or a verdict naming why the source could not be read.
    """
    condition_type = str(condition_config.get("type") or "")
    evaluator = CONDITION_EVALUATORS.get(condition_type)
    if evaluator is None:
        # A config written by another release: nothing to read, loudly logged
        # — never a crash, never a silent fire.
        logger.warning("routine_condition_unknown_type", condition_type=condition_type)
        return ConditionVerdict(error="unavailable")
    section = CONDITION_SECTIONS[condition_type]
    async with _on_the_record(user, run_id, session_id):
        started = perf_counter()
        try:
            verdict = await evaluator(user, dict(condition_config))
        except ConnectorNotConfiguredError:
            # Nothing was there to open (no connector, no location): not a
            # consultation, and something the person can fix.
            return ConditionVerdict(error="not_configured")
        except SOURCE_FAILURES as exc:
            _record(user, section, started, failed=True)
            logger.warning(
                "routine_condition_evaluation_failed",
                condition_type=condition_type,
                error_type=type(exc).__name__,
                # How the source failed, in its own bounded vocabulary.
                error_code=exc.error_code,
            )
            return ConditionVerdict(error="unavailable")
        except Exception as exc:
            _record(user, section, started, failed=True)
            # Not a source's answer: the check itself broke, and only its
            # traceback says where (the person still reads « could not be read »).
            logger.exception(
                "routine_condition_evaluation_unexpected_error",
                condition_type=condition_type,
                error_type=type(exc).__name__,
            )
            return ConditionVerdict(error="unavailable")
        _record(user, section, started, failed=False)
        return verdict


def _record(user: User, section: str, started: float, *, failed: bool) -> None:
    """File the one consultation a check made."""
    record_surface_consultations(
        surface=CONSULTATION_SURFACE,
        user_id=user.id,
        opened=[section],
        failed=[section] if failed else [],
        duration_ms=int((perf_counter() - started) * 1000),
    )

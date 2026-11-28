"""What a brief reads around a mail: who sent it, its conversation, the reader's own records.

ONE reader per run of the analysis (:class:`ContextReader`): what every mail of a run shares —
the address book, the tasks due and the reminders of the window — is read ONCE, and a day of
the calendar once, whatever the number of mails briefed. The window is the days a model is told
of (``mail_block.last_listed_day``); a day of the calendar is read by its own window, so the
provider says what touches it. Every source answers its outcome (``sources.SourceStatus``):
nothing connected is ``disabled``, a read that failed or timed out ``unavailable`` — never « none »,
which a brief would read as a free afternoon. The run knows what it opened and what failed, for
the consultation register its runner files.

Nothing is held across a wait (ADR-304): a client is opened through its door for one read, a
session only around the reminders' query. Tasks and reminders accompany a brief, they never
call for one: they say nothing of the mail itself (:attr:`MailContext.briefable`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog

from src.core.config import settings
from src.core.constants import (
    MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS,
    MAIL_ANALYSIS_EVENTS_PER_DAY_MAX,
    MAIL_ANALYSIS_RECORDS_PER_KIND_MAX,
    TASK_LISTS_READ_MAX,
)
from src.core.task_due import in_due_order, task_due_day
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable, open_active_client
from src.domains.connectors.calendar_access import CalendarAccess, open_active_calendar
from src.domains.connectors.clients.calendar_lists import event_key, read_owned_events
from src.domains.connectors.clients.event_order import soonest_first
from src.domains.connectors.clients.task_lists import (
    PROVIDER_FAILURES,
    TaskListing,
    read_every_task_list,
)
from src.domains.mail_analysis.mail_block import last_listed_day
from src.domains.mail_analysis.records import (
    Record,
    event_record,
    reminder_record,
    task_record,
)
from src.domains.mail_analysis.rules import days_to_read
from src.domains.mail_analysis.sender import (
    SENDER_SCOPE,
    AddressBook,
    MailSender,
    SenderContext,
    address_book,
    identify,
    read_sender,
)
from src.domains.mail_analysis.sort import SortedMail
from src.domains.mail_analysis.sources import Section, SourceStatus
from src.domains.mail_analysis.thread import ConversationReader, read_thread
from src.domains.reminders.models import Reminder
from src.domains.reminders.repository import ReminderRepository
from src.domains.workbench.calendar_times import window_bounds
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: The sections a run files, as the consultation register names them.
ADDRESS_BOOK: Final = "address_book"
CALENDAR: Final = "calendar"
TASKS: Final = "tasks"
REMINDERS: Final = "reminders"
MAIL: Final = "mail"
#: One page of a task list: Google Tasks' own maximum; the due filter is the provider's.
_TASKS_PAGE: Final = 100
_NO_BOOK: Final = AddressBook(by_address={}, by_name={})


def records_window(today: date) -> tuple[date, date]:
    """The days the reader's tasks and reminders are read for: today to the last listed day."""
    return today, last_listed_day(today)


def _joined(days: Sequence[Section[Record]]) -> Section[Record]:
    """The events of several days as one answer, an event spanning two of them once.

    One day that could not be read makes the whole answer unread: what an appointment runs
    into is never said on part of its days.
    """
    for status in ("unavailable", "disabled"):
        if any(day.status == status for day in days):
            return Section(status)
    seen: set[tuple[str, str]] = set()
    items: list[Record] = []
    for record in (record for day in days for record in day.items):
        key = (record.container, record.target)
        if not record.target or key not in seen:
            seen.add(key)
            items.append(record)
    return Section("used" if items else "empty", tuple(items), cut=any(day.cut for day in days))


def _due_by(
    tasks: Sequence[dict[str, Any]], last_day: date, zone: ZoneInfo, *, partial: bool
) -> Section[Record]:
    """The tasks due by ``last_day``, the overdue included, soonest first, the cut said."""
    dated = [
        task
        for task in in_due_order(list(tasks), zone)
        if (day := task_due_day(task, zone)) is not None and day <= last_day
    ]
    records = [record for task in dated if (record := task_record(task, zone))]
    kept = tuple(records[:MAIL_ANALYSIS_RECORDS_PER_KIND_MAX])
    cut = partial or len(records) > len(kept)
    return Section("used" if kept else "empty", kept, cut=cut)


async def _pending_reminders(user_id: UUID, *, before: datetime, limit: int) -> list[Reminder]:
    """The reminders still to ring before ``before``, soonest first, in a session of their own."""
    async with get_db_context() as db:
        return await ReminderRepository(db).get_pending_for_user(
            user_id, limit=limit, firing_before=before
        )


@dataclass(frozen=True, slots=True)
class MailContext:
    """Everything a brief reads around one mail.

    Attributes:
        sender: Who sent it, and what is known of them.
        thread: The earlier messages of its conversation.
        events: The events of the days of the appointment it sets or moves.
        tasks: The reader's tasks due in the window.
        reminders: The reader's reminders ringing in the window.
    """

    sender: SenderContext
    thread: Section[str]
    events: Section[Record]
    tasks: Section[Record]
    reminders: Section[Record]

    @property
    def briefable(self) -> bool:
        """Whether something known bears on THIS mail: its sender, its conversation, its day.

        The tasks and reminders of the window are the reader's whatever mail arrives: they
        accompany a brief, they never call for one.
        """
        return any(section.status == "used" for section in (self.sender, self.thread, self.events))


class ContextReader:
    """One run's reads of what every mail it briefs shares, each made once.

    Attributes:
        user_id: The reader.
        zone: Their zone.
        first_day: The first day of the window (today on their wall).
        last_day: Its last day.
        opened: The sections the run opened.
        failed: The sections a read of which failed.
    """

    def __init__(self, user_id: UUID, *, zone: ZoneInfo, today: date) -> None:
        """Start a run's reader.

        Args:
            user_id: The reader.
            zone: Their zone.
            today: The current date on their wall.
        """
        self.user_id = user_id
        self.zone = zone
        self.first_day, self.last_day = records_window(today)
        self.opened: set[str] = set()
        self.failed: set[str] = set()
        self._locks = {key: asyncio.Lock() for key in (ADDRESS_BOOK, TASKS, REMINDERS, CALENDAR)}
        self._book: tuple[SourceStatus, AddressBook] | None = None
        self._tasks: Section[Record] | None = None
        self._reminders: Section[Record] | None = None
        self._days: dict[date, Section[Record]] = {}
        self._senders: dict[str, SenderContext] = {}
        self._sender_locks: dict[str, asyncio.Lock] = {}

    def note(self, section: str, *, failed: bool) -> None:
        """File that a section was opened, and whether its read failed."""
        self.opened.add(section)
        if failed:
            self.failed.add(section)

    def _unopened(self, section: str, reason: ClientUnavailable) -> SourceStatus:
        """What a client that could not be opened means: nothing connected, or a read refused."""
        if reason is ClientUnavailable.NO_CONNECTOR:
            return "disabled"
        self.note(section, failed=True)
        return "unavailable"

    def _failed(self, section: str, failure: BaseException) -> SourceStatus:
        # Facts only (ADR-317): the type, never what a provider said.
        logger.warning(
            "mail_analysis_source_unread", source=section, error_type=type(failure).__name__
        )
        self.note(section, failed=True)
        return "unavailable"

    @property
    def _window_end(self) -> datetime:
        """The end of the window's last day, on the reader's wall."""
        return datetime.combine(self.last_day + timedelta(days=1), time.min, tzinfo=self.zone)

    async def book(self) -> tuple[SourceStatus, AddressBook]:
        """The address book, read once for the run (the e-mail recipients' cached book).

        Filed as opened on a LIVE read alone: a book its cache served opened nothing.
        """
        async with self._locks[ADDRESS_BOOK]:
            if self._book is None:
                self._book = await self._read_book()
            return self._book

    async def _read_book(self) -> tuple[SourceStatus, AddressBook]:
        try:
            async with asyncio.timeout(MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS):
                async with open_active_client("contacts", self.user_id) as opened:
                    if not isinstance(opened, ActiveClient):
                        return self._unopened(ADDRESS_BOOK, opened), _NO_BOOK
                    directory = await opened.client.list_email_directory(
                        settings.email_share_directory_max_contacts
                    )
        except Exception as failure:  # noqa: BLE001 — a source that failed is said
            return self._failed(ADDRESS_BOOK, failure), _NO_BOOK
        # A book served from its cache opened no provider: a cache hit is not a consultation
        # (ADR-263), as the e-mail recipients' suggestions file this same book.
        if not directory.from_cache:
            self.note(ADDRESS_BOOK, failed=False)
        book = address_book(directory)
        return ("used" if book.by_name else "empty"), book

    async def tasks(self) -> Section[Record]:
        """The open tasks due by the window's end, the overdue included, soonest first."""
        async with self._locks[TASKS]:
            if self._tasks is None:
                self._tasks = await self._read_tasks()
            return self._tasks

    async def _read_tasks(self) -> Section[Record]:
        due_max = self._window_end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        listing = TaskListing(max_results=_TASKS_PAGE, due_max=due_max)
        try:
            async with asyncio.timeout(MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS):
                async with open_active_client("tasks", self.user_id) as opened:
                    if not isinstance(opened, ActiveClient):
                        return Section(self._unopened(TASKS, opened))
                    every = await read_every_task_list(
                        opened.client,
                        listing,
                        lists_max=TASK_LISTS_READ_MAX,
                        failures=PROVIDER_FAILURES,
                    )
        except Exception as failure:  # noqa: BLE001 — a source that failed is said
            return Section(self._failed(TASKS, failure))
        tasks = every.tasks()
        if not tasks and every.first_failure is not None:
            return Section(self._failed(TASKS, every.first_failure))
        self.note(TASKS, failed=False)
        return _due_by(tasks, self.last_day, self.zone, partial=every.partial)

    async def reminders(self) -> Section[Record]:
        """The reminders still to ring in the window, soonest first."""
        async with self._locks[REMINDERS]:
            if self._reminders is None:
                self._reminders = await self._read_reminders()
            return self._reminders

    async def _read_reminders(self) -> Section[Record]:
        try:
            rows = await _pending_reminders(
                self.user_id,
                before=self._window_end,
                limit=MAIL_ANALYSIS_RECORDS_PER_KIND_MAX + 1,
            )
        except Exception as failure:  # noqa: BLE001 — a source that failed is said
            return Section(self._failed(REMINDERS, failure))
        self.note(REMINDERS, failed=False)
        records = tuple(
            reminder_record(row.id, row.content, row.trigger_at, self.zone)
            for row in rows[:MAIL_ANALYSIS_RECORDS_PER_KIND_MAX]
        )
        cut = len(rows) > MAIL_ANALYSIS_RECORDS_PER_KIND_MAX
        return Section("used" if records else "empty", records, cut=cut)

    async def events(self, days: Sequence[date]) -> Section[Record]:
        """The events of the days asked, each day read once for the run.

        A day that could not be read makes the whole answer ``unavailable``: what an
        appointment runs into is never said on part of its days.
        """
        wanted = tuple(sorted(set(days)))
        if not wanted:
            return Section("empty")
        async with self._locks[CALENDAR]:
            missing = [day for day in wanted if day not in self._days]
            if missing:
                self._days.update(await self._read_days(missing))
        return _joined([self._days[day] for day in wanted])

    async def _read_days(self, days: Sequence[date]) -> dict[date, Section[Record]]:
        try:
            async with asyncio.timeout(MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS):
                async with open_active_calendar(self.user_id) as access:
                    if not isinstance(access, CalendarAccess):
                        status = self._unopened(CALENDAR, access)
                        return {day: Section(status) for day in days}
                    read = {day: await self._read_day(access, day) for day in days}
        except Exception as failure:  # noqa: BLE001 — a source that failed is said
            status = self._failed(CALENDAR, failure)
            return {day: Section(status) for day in days}
        self.note(CALENDAR, failed=False)
        return read

    async def _read_day(self, access: CalendarAccess, day: date) -> Section[Record]:
        owned = await read_owned_events(
            access.client,
            access.calendar_id,
            [window_bounds(day, day, self.zone)],
            bound=MAIL_ANALYSIS_EVENTS_PER_DAY_MAX,
        )
        records = [
            record
            for event in soonest_first(owned.events)
            if (
                record := event_record(
                    event,
                    self.zone,
                    calendar_id=owned.calendar_of.get(event_key(event), access.calendar_id),
                )
            )
        ]
        return Section("used" if records else "empty", tuple(records), cut=owned.cut)

    async def sender(self, who: MailSender, book_status: SourceStatus) -> SenderContext:
        """What is known of a sender, a contact's overview read once for the run.

        Several mails of one person in a run cost one overview — and one filing of it.
        """
        if who.kind != "contact":
            return await read_sender(self.user_id, who, book_status)
        async with self._sender_locks.setdefault(who.name, asyncio.Lock()):
            known = self._senders.get(who.name)
            if known is None:
                known = await read_sender(self.user_id, who, book_status)
                self._senders[who.name] = known
                self._note_overview(known)
            return known

    def _note_overview(self, known: SenderContext) -> None:
        """File the overview's sections: each answered, or failed.

        A contact is known only from a book that was read, so its overview was asked.
        """
        unread = (
            {section.value for section in SENDER_SCOPE.sections}
            if known.status == "unavailable"
            else set(known.unavailable)
        )
        for section in SENDER_SCOPE.sections:
            self.note(section.value, failed=section.value in unread)


async def read_conversation(
    reader: ContextReader, mailbox: ConversationReader, mail: Mapping[str, Any]
) -> Section[str]:
    """The earlier messages of one mail's conversation, read ONCE, before its sort.

    The sort reads them to understand what the mail answers, the brief the same lines (handed to
    :func:`read_context`, never read again).

    Args:
        reader: The run's reader.
        mailbox: The mailbox the mail is in.
        mail: The mail, as its client read it whole.

    Returns:
        The lines, or why there are none. Never raises for a read that failed.
    """
    thread = await read_thread(mailbox, mail, reader.zone)
    # The mail itself was read from the mailbox: a conversation it could not read is its failure.
    reader.note(MAIL, failed=thread.status == "unavailable")
    return thread


async def read_context(
    reader: ContextReader,
    mail: Mapping[str, Any],
    sorted_mail: SortedMail,
    *,
    thread: Section[str],
    own_address: str,
) -> MailContext:
    """Everything a brief reads around one mail, its sources read side by side.

    Args:
        reader: The run's reader.
        mail: The mail, as its client read it whole.
        sorted_mail: Its sort (the appointment's days come from it).
        thread: Its conversation, read before its sort (:func:`read_conversation`).
        own_address: The address of the mailbox.

    Returns:
        The context. Never raises for a source that failed.
    """
    book_status, book = await reader.book()
    sender = identify(str(mail.get("from") or ""), book, own_address)
    days = days_to_read(sorted_mail.event_on, sorted_mail.event_was)
    known, events, tasks, reminders = await asyncio.gather(
        reader.sender(sender, book_status),
        reader.events(days),
        reader.tasks(),
        reader.reminders(),
    )
    return MailContext(known, thread, events, tasks, reminders)


__all__ = [
    "ADDRESS_BOOK",
    "CALENDAR",
    "MAIL",
    "REMINDERS",
    "TASKS",
    "ContextReader",
    "MailContext",
    "read_context",
    "read_conversation",
    "records_window",
]

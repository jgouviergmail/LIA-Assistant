"""The panel above the Tools' mailbox: every visible row judged at this reading, one page shown.

What a person sees is the analysis' own record, read BY HAND in the Tools (ADR-369): no model
runs here and no register row is filed. The rows of the mailbox the Tools open (``source``)
are read in one statement and each is judged NOW — the person's correction, else the mail's
nature and how much it presses today (``rules.pressing``): a table read on Wednesday never shows
Monday's judgement. They are counted whole (ADR-185), ordered the most pressing first — mails
still being analysed and those whose analysis failed above them, nothing yet saying how much
they press —, then paged; only the page's words are decrypted. Whether the page's mails were
answered is asked through the one door (``inbox.answered_of``, fail-open), no session held
meanwhile (ADR-304); a mail answered stays shown until the end of the day it was answered.
Beside them, what the person's analysis did since their day began and what it was billed for
it (``spend.spent_since``), whichever mailbox is open: every cost is shown.
Without an open mailbox no row is shown: the rows of another mailbox are never shown.
The reading is the account's on its wall — who, and in which zone its day runs —, whoever asks:
the Tools' screen and the assistant's tool (``agents/tools/mail_analysis_tools``) read the same.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Final
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.connectors.act_refusals import NOT_CONNECTED, RECONNECT_REQUIRED
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable, open_active_client
from src.domains.mail_analysis.availability import analysis_available
from src.domains.mail_analysis.inbox import answered_of
from src.domains.mail_analysis.models import MailAnalysisItem, MailAnalysisPreferences
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.domains.mail_analysis.privacy import MailHeader, open_header
from src.domains.mail_analysis.record import AnalysisRecord, open_record
from src.domains.mail_analysis.repository import MailAnalysisItemRepository
from src.domains.mail_analysis.rules import displayed_category, pressing
from src.domains.mail_analysis.schemas import (
    MailAnalysisCounts,
    MailAnalysisMark,
    MailAnalysisMarks,
    MailAnalysisPanel,
    MailAnalysisReadState,
    MailAnalysisRowOut,
    MailAnalysisToday,
    MailBillOut,
    MailboxState,
    MailItemOut,
    MailLabelOut,
    MailProposalOut,
    MailRecordTarget,
)
from src.domains.mail_analysis.source import MAILBOX_CATEGORY, opening, source_of
from src.domains.mail_analysis.spend import spent_since
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailCategory, MailPriority
from src.domains.usage_limits.enforcement import spend_blocked
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: The categories in the order the panel shows them, the most pressing first.
_RANK = {category: index for index, category in enumerate(MailCategory)}
_EMPTY_HEADER = MailHeader(sender_name="", sender_address="", subject="")
#: A row with no category yet whose analysis is under way (its sort, or its brief).
_AWAITING = frozenset({MailAnalysisStatus.PENDING, MailAnalysisStatus.SORTED})


@dataclass(frozen=True, slots=True)
class Shown:
    """One row as the panel reads it, its category and priority judged at this reading.

    Attributes:
        row: The row's columns, read in one statement.
        category: The person's correction, else the analysis' now; None before any.
        priority: How much it presses now; None before its sort.
    """

    row: MailAnalysisItem
    category: MailCategory | None
    priority: MailPriority | None

    @property
    def rank(self) -> tuple[int, float]:
        """Where it stands: no category yet first, then the categories, then mails analysed
        with nothing to judge (answered before their analysis); the newest first within."""
        if self.category is not None:
            position = 1 + _RANK[self.category]
        elif self.row.status is MailAnalysisStatus.READY:
            position = 1 + len(_RANK)
        else:
            position = 0
        return position, -self.row.received_at.timestamp()


def _now() -> datetime:
    """The panel's clock (one seam, so a test pins the day without patching ``datetime``)."""
    return datetime.now(UTC)


def judged(row: MailAnalysisItem, *, today: date, zone: ZoneInfo) -> Shown:
    """A row's category and priority at this reading (see the module)."""
    priority: MailPriority | None = None
    analysed: MailCategory | None = None
    if row.nature is not None and row.priority is not None:
        moments = tuple(day for day in (row.event_on, row.event_was_on) if day is not None)
        priority = pressing(
            row.nature,
            row.priority,
            row.deadline_on,
            received=row.received_at.astimezone(zone).date(),
            today=today,
            moments=moments,
            changed=row.event_was_on is not None,
        )
        analysed = displayed_category(row.nature, priority)
    return Shown(row=row, category=row.person_category or analysed, priority=priority)


def still_shown(row: MailAnalysisItem, *, day_start: datetime) -> bool:
    """Whether a row is shown: never answered, or answered since the day began."""
    return row.answered_at is None or row.answered_at >= day_start


def counted(shown: Sequence[Shown]) -> MailAnalysisCounts:
    """What every visible row amounts to, exact: each row counted once, where it is shown —
    in its category when it has one (the person's included, on a mail still being analysed
    or whose analysis failed), else by why it has none — so the parts add up to the total."""
    by_category = dict.fromkeys(MailCategory, 0)
    without: list[MailAnalysisStatus] = []
    for item in shown:
        if item.category is not None:
            by_category[item.category] += 1
        else:
            without.append(item.row.status)
    return MailAnalysisCounts(
        by_category=by_category,
        pending=sum(status in _AWAITING for status in without),
        failed=without.count(MailAnalysisStatus.FAILED),
        unjudged=without.count(MailAnalysisStatus.READY),
        total=len(shown),
    )


def _header(sealed: str | None) -> MailHeader:
    if sealed is None:
        return _EMPTY_HEADER
    try:
        return open_header(sealed)
    except ValueError as failure:
        # Facts only (ADR-317): the value may hold a third party's words.
        logger.warning("mail_analysis_header_unreadable", error_type=type(failure).__name__)
        return _EMPTY_HEADER


def _record(sealed: str | None) -> AnalysisRecord:
    return (open_record(sealed) if sealed else None) or AnalysisRecord()


#: A row's sealed header and analysis, as :meth:`MailAnalysisItemRepository.words` reads them.
Words = tuple[str | None, str | None]


def row_out(
    item: Shown, *, words: Words = (None, None), answered_at: datetime | None = None
) -> MailAnalysisRowOut:
    """One shown row, its words decrypted (a value it cannot read shows as empty).

    Args:
        item: The row, judged.
        words: Its sealed header and analysis.
        answered_at: When it was answered, if this reading just learnt it.

    Returns:
        The row as the panel shows it.
    """
    row, header, record = item.row, _header(words[0]), _record(words[1])
    bill = record.bill
    return MailAnalysisRowOut(
        id=row.id,
        message_id=row.message_id,
        thread_id=row.thread_id,
        received_at=row.received_at,
        sender_name=header.sender_name,
        sender_address=header.sender_address,
        subject=header.subject,
        status=row.status,
        category=item.category,
        corrected=row.person_category is not None,
        nature=row.nature,
        priority=item.priority,
        deadline_on=row.deadline_on,
        event_start=record.event_start,
        event_on=row.event_on,
        event_was_at=record.event_was_at,
        event_was_on=record.event_was_on,
        summary=record.summary,
        briefed=record.briefed,
        needs=list(record.needs),
        items=[MailItemOut(**item.model_dump()) for item in record.items],
        proposals=[
            MailProposalOut(
                kind=proposal.kind,
                record=(
                    MailRecordTarget(**proposal.record.model_dump()) if proposal.record else None
                ),
                item=MailItemOut(**proposal.item.model_dump()) if proposal.item else None,
            )
            for proposal in record.proposals
        ],
        bill=MailBillOut(**bill.model_dump()) if bill is not None else None,
        in_the_way=[MailRecordTarget(**target.model_dump()) for target in record.in_the_way],
        sender_kind=record.sender,
        sender_contact_name=record.sender_name,
        answered_at=row.answered_at or answered_at,
        error_code=row.error_code,
        label=MailLabelOut(**record.label.model_dump()) if record.label is not None else None,
    )


@dataclass(frozen=True, slots=True)
class _Reading:
    """The instant of a reading, on the person's wall: what day it is, where it started."""

    zone: ZoneInfo
    now: datetime

    @property
    def today(self) -> date:
        """The person's day at this reading."""
        return self.now.astimezone(self.zone).date()

    @property
    def day_start(self) -> datetime:
        """The instant that day began, on the person's wall."""
        return datetime.combine(self.today, time.min, tzinfo=self.zone)

    def shown(self, rows: Sequence[MailAnalysisItem]) -> list[Shown]:
        """The rows still shown, each judged at this reading, the most pressing first."""
        today, day_start = self.today, self.day_start
        return sorted(
            (
                judged(row, today=today, zone=self.zone)
                for row in rows
                if still_shown(row, day_start=day_start)
            ),
            key=lambda item: item.rank,
        )


def shown_at(rows: Sequence[MailAnalysisItem], *, zone: ZoneInfo, now: datetime) -> list[Shown]:
    """The rows still shown at ``now``, each judged as the panel judges it, the most pressing
    first — the panel's own reading, for a reader of its judgement elsewhere (the feed, ADR-422).

    Args:
        rows: The rows of the mailbox, as :meth:`MailAnalysisItemRepository.shown` reads them.
        zone: The person's display zone: where their day starts.
        now: The instant of the reading.

    Returns:
        The rows still shown, judged.
    """
    return _Reading(zone=zone, now=now).shown(rows)


async def _today(db: AsyncSession, user_id: UUID, *, since: datetime) -> MailAnalysisToday:
    """What the person's analysis did since ``since``, and what it was billed for it."""
    return MailAnalysisToday(
        mails=await MailAnalysisItemRepository(db).sorted_since(user_id, since),
        cost_eur=await spent_since(db, user_id, since=since),
    )


@dataclass(frozen=True, slots=True)
class _Ask:
    """What the panel was asked: the reading's filter and page."""

    category: MailCategory | None
    limit: int
    offset: int

    def matching(self, shown: Sequence[Shown]) -> list[Shown]:
        """The shown rows the filter keeps, in their order."""
        return [item for item in shown if self.category is None or item.category is self.category]

    def page(self, matching: Sequence[Shown]) -> Sequence[Shown]:
        """The page of them asked for."""
        return matching[self.offset : self.offset + self.limit]


async def _paused(
    user_id: UUID, preferences: MailAnalysisPreferences | None, *, available: bool
) -> bool:
    """Whether an analysis switched on is held by a spending ceiling, at this reading."""
    if not (available and preferences and preferences.enabled):
        return False
    return await spend_blocked(user_id)


#: What a mailbox that cannot be opened NOW amounts to, in the codes a failed read is said by.
_UNOPENED: Final[dict[MailboxState, str]] = {
    "none": NOT_CONNECTED,
    "unavailable": RECONNECT_REQUIRED,
}


def read_state(
    preferences: MailAnalysisPreferences | None, mailbox: MailboxState
) -> MailAnalysisReadState:
    """Where the read of the mailbox stands, as it stands NOW.

    The preferences keep why the LAST read failed; the panel has just tried to open the
    mailbox, which says more. Measured 2026-11-25: a mailbox connected again kept « this tool
    is not connected » on the panel until the next sweep read, five minutes later. So a failure
    of the connection is said from the present: a mailbox that opens contradicts the one a past
    read recorded (the next read is on its way), and one that does not open is said at once,
    before any read failed on it. A failure that is not about the connection stays as recorded.

    Args:
        preferences: The person's preferences, when they have any.
        mailbox: Whether the mailbox could be opened for this reading.

    Returns:
        The read's state the panel and the assistant are told.
    """
    if preferences is None:
        return MailAnalysisReadState(
            synced_at=None, requested_at=None, failures=0, error_code=None, more_to_read=False
        )
    code, failures = preferences.sync_error_code, preferences.sync_failures
    if not preferences.enabled:
        pass  # nothing is read while the analysis is off: nothing more to say of its mailbox
    elif mailbox in _UNOPENED:
        code = _UNOPENED[mailbox]
    elif code in _UNOPENED.values():
        code, failures = None, 0
    return MailAnalysisReadState(
        synced_at=preferences.synced_at,
        requested_at=preferences.sync_requested_at,
        failures=failures,
        error_code=code,
        more_to_read=preferences.more_to_read,
    )


def _panel(
    preferences: MailAnalysisPreferences | None,
    *,
    available: bool,
    paused: bool,
    mailbox: MailboxState,
    today: MailAnalysisToday,
    shown: Sequence[Shown],
    matching: int,
    page: Sequence[Shown],
    ask: _Ask,
    answered: dict[str, datetime] | None = None,
    words: dict[UUID, Words] | None = None,
) -> MailAnalysisPanel:
    learnt, sealed = answered or {}, words or {}
    return MailAnalysisPanel(
        available=available,
        enabled=bool(preferences and preferences.enabled),
        since_on=preferences.since_on if preferences else None,
        whole_inbox=bool(preferences and preferences.whole_inbox),
        attachment_text_enabled=preferences.attachment_text_enabled if preferences else True,
        paused=paused,
        stopped=bool(preferences and preferences.stopped_at is not None),
        mailbox=mailbox,
        read=read_state(preferences, mailbox),
        today=today,
        under_way=sum(item.row.status in _AWAITING for item in shown),
        counts=counted(shown),
        rows=[
            row_out(
                item,
                words=sealed.get(item.row.id, (None, None)),
                answered_at=learnt.get(item.row.message_id),
            )
            for item in page
        ],
        matching=matching,
        limit=ask.limit,
        offset=ask.offset,
        tracked_max=settings.mail_analysis_tracked_max,
    )


async def _mark_answered(
    opened: ActiveClient, user_id: UUID, page: Sequence[Shown], *, zone: ZoneInfo, now: datetime
) -> dict[str, datetime]:
    """Ask the one door whether the page's mails were answered, and keep what it says.

    Returns:
        When each mail it says was answered was, by provider id.
    """
    refs = [(item.row.message_id, item.row.thread_id) for item in page if not item.row.answered_at]
    answered = await answered_of(opened.client, refs, zone=zone) if refs else {}
    if answered:
        async with get_db_context() as db:
            await MailAnalysisItemRepository(db).mark_answered(
                user_id, source_of(opened), answered, now=now
            )
    return answered


async def read_panel(
    owner: UUID, zone: ZoneInfo, *, category: MailCategory | None, limit: int, offset: int
) -> MailAnalysisPanel:
    """Everything the panel shows, in one reading (see the module).

    Args:
        owner: The account read.
        zone: Its display zone: where its day starts, on which wall rows are judged.
        category: Only the rows of this category, when given.
        limit: The page's size.
        offset: Rows skipped before the page.

    Returns:
        The panel.
    """
    reading = _Reading(zone=zone, now=_now())
    ask = _Ask(category=category, limit=limit, offset=offset)
    async with get_db_context() as db:
        preferences = await MailAnalysisPreferencesRepository(db).of(owner)
        today = await _today(db, owner, since=reading.day_start)
    available = await analysis_available()
    paused = await _paused(owner, preferences, available=available)
    async with opening(open_active_client(MAILBOX_CATEGORY, owner)) as opened:
        if not isinstance(opened, ActiveClient):
            none = opened is ClientUnavailable.NO_CONNECTOR
            return _panel(
                preferences,
                available=available,
                paused=paused,
                mailbox="none" if none else "unavailable",
                today=today,
                shown=(),
                matching=0,
                page=(),
                ask=ask,
            )
        async with get_db_context() as db:
            rows = await MailAnalysisItemRepository(db).shown(owner, source_of(opened))
        shown = reading.shown(rows)
        matching = ask.matching(shown)
        page = ask.page(matching)
        answered = (
            await _mark_answered(opened, owner, page, zone=reading.zone, now=reading.now)
            if available
            else {}
        )
    async with get_db_context() as db:
        words = await MailAnalysisItemRepository(db).words(owner, [item.row.id for item in page])
    return _panel(
        preferences,
        available=available,
        paused=paused,
        mailbox="connected",
        today=today,
        shown=shown,
        matching=len(matching),
        page=page,
        ask=ask,
        answered=answered,
        words=words,
    )


async def read_marks(owner: UUID, zone: ZoneInfo, message_ids: Sequence[str]) -> MailAnalysisMarks:
    """The category of each listed mail the analysis holds, as the panel shows it.

    Where the analysis covers the list — it is on, and reads the mailbox read now — its
    categories are authoritative for the list's sort chip (owner, 2026-11-25): one judgement of
    a mail, never a second one paid to disagree with it. Elsewhere it marks nothing.

    Args:
        owner: The account read.
        zone: Its display zone (see :func:`read_panel`).
        message_ids: The mails the list shows.

    Returns:
        The marks; ``covers`` False when the analysis is off or no mailbox is open.
    """
    reading = _Reading(zone=zone, now=_now())
    async with get_db_context() as db:
        preferences = await MailAnalysisPreferencesRepository(db).of(owner)
    if preferences is None or not preferences.enabled:
        return MailAnalysisMarks(covers=False, items=[])
    async with opening(open_active_client(MAILBOX_CATEGORY, owner)) as opened:
        if not isinstance(opened, ActiveClient):
            return MailAnalysisMarks(covers=False, items=[])
        source = source_of(opened)
    async with get_db_context() as db:
        rows = await MailAnalysisItemRepository(db).shown_of(owner, source, message_ids)
    marks = [
        MailAnalysisMark(message_id=item.row.message_id, category=item.category)
        for item in reading.shown(rows)
    ]
    return MailAnalysisMarks(covers=True, items=marks)


__all__ = [
    "Shown",
    "counted",
    "judged",
    "read_marks",
    "read_panel",
    "read_state",
    "row_out",
    "still_shown",
]

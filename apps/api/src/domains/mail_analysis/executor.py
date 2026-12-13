"""The executor: one person's due mails analysed — the sort, then the brief where it applies.

ONE run of a person (:func:`analyse_due`), inside the runner's accounting
(``infrastructure/scheduler/mail_analysis_runs``: ``out_of_turn_spend``): every model call's
tokens are recorded there through the handler it is given, and committed after each mail, so
both ceilings read them before the next call. A ceiling that already refuses the person stops
the run before anything is claimed, and a run with no mail due opens nothing. Otherwise the
mailbox is opened once and up to ``MAIL_ANALYSIS_ROWS_CONCURRENCY`` mails are analysed at a
time, each CLAIMED when its analysis starts — the newest first, at most
``MAIL_ANALYSIS_ROWS_PER_RUN`` —, then:

- read whole, as the mailbox's other readers read it (``mailbox_mark`` not asked: Graph then
  lists the files; Gmail from its cache, the part tree the attachment door reads again); a mail
  its provider no longer finds is marked left;
- the first document's text read with it, when the person AND the operator allow it;
- SORTED, for a row due for its sort — a row due for its brief keeps the sort it holds;
- for a mail worth reading (neither billing nor noise), what is known around it read
  (``context.read_context``), and BRIEFED when something known bears on it
  (``MailContext.briefable``);
- its record written, conditioned on the claim (``repository.settle``).

A ceiling reached mid-run stops it where it stands: a sort already answered is kept, its brief
due again; what the run did not finish is released untouched, no attempt counted — « paused » is
the ceiling's own verdict, read where it is shown. A mailbox that refuses this account (gone,
to reconnect, throttling) stops the run the same way. Any other failure counts an attempt,
tried again later (``MAIL_ANALYSIS_RETRY_MINUTES``); past its attempts a row is said ``failed``
(the person may retry) or, holding its sort, shows that sort alone. A cancelled run releases its
claims through the cancellation (ADR-263); rows whose mail left the inbox past the grace period
are purged. No session is held across a wait (ADR-304).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, Final, Literal, Protocol
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import structlog
from langchain_core.callbacks import BaseCallbackHandler

from src.core.config import settings
from src.core.constants import (
    MAIL_ANALYSIS_ATTEMPTS_MAX,
    MAIL_ANALYSIS_CLAIM_STALE_MINUTES,
    MAIL_ANALYSIS_LEFT_GRACE_DAYS,
    MAIL_ANALYSIS_RETRY_MINUTES,
    MAIL_ANALYSIS_ROWS_CONCURRENCY,
    MAIL_ANALYSIS_ROWS_PER_RUN,
)
from src.core.exceptions import UsageLimitExceededError
from src.core.i18n import normalize_language
from src.core.time_utils import resolve_user_timezone
from src.domains.connectors.act_refusals import (
    ITEM_GONE,
    NOT_CONNECTED,
    PROVIDER_RATE_LIMITED,
    RECONNECT_REQUIRED,
    classify_provider_failure,
)
from src.domains.connectors.active_client import ActiveClient, open_active_client
from src.domains.mail_analysis.attachment import (
    AttachmentDownloader,
    attachment_facts,
    first_document,
    read_document,
)
from src.domains.mail_analysis.brief import brief_mail
from src.domains.mail_analysis.context import (
    MAIL,
    ContextReader,
    MailContext,
    read_context,
    read_conversation,
)
from src.domains.mail_analysis.labels import (
    NO_LABELS,
    OwnLabels,
    label_kind_of,
    own_labels_of,
)
from src.domains.mail_analysis.labels_cache import remembered_labels
from src.domains.mail_analysis.mail_block import (
    DocumentText,
    MailForModel,
    mail_for_model,
    now_words,
    wall_stamp,
)
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.domains.mail_analysis.record import AnalysisRecord, open_record, recorded, seal_record
from src.domains.mail_analysis.repository import ClaimedRow, MailAnalysisItemRepository, Settlement
from src.domains.mail_analysis.rules import SILENT_NATURES, addressing, day_of
from src.domains.mail_analysis.sender import MailSender
from src.domains.mail_analysis.sort import Bill, SortContext, SortedMail, sort_mail
from src.domains.mail_analysis.source import MAILBOX_CATEGORY, MailSource, opening, source_of
from src.domains.mail_analysis.sources import Section
from src.domains.mail_analysis.thread import ConversationReader
from src.domains.mail_analysis.vocabulary import MailAnalysisError, MailAnalysisStatus
from src.domains.usage_limits.enforcement import spend_blocked
from src.domains.users.models import User
from src.domains.workbench.mail_folders import own_folders
from src.domains.workbench.mail_projection import attachments_of
from src.domains.workbench.schemas.mail import MailAttachment
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: What a run's instants are read from (a seam, so a test pins the clock).
Clock = Callable[[], datetime]
#: Why a run stopped before its mails were done.
StopReason = Literal["ceiling", "mailbox"]
#: The step a failure is counted against: the mail's read, its sort, or a defect nothing named.
FailedStep = Literal["read", "sort", "defect"]
#: Refusals that are the mailbox's, never one mail's: the run stops, no attempt is counted.
_MAILBOX_REFUSALS: Final = frozenset({NOT_CONNECTED, RECONNECT_REQUIRED, PROVIDER_RATE_LIMITED})
#: The sender a silent mail's record names: nothing was read about it.
_UNREAD_SENDER: Final = MailSender("unknown")


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AnalysedMailbox(ConversationReader, AttachmentDownloader, Protocol):
    """What analysing a mail needs of a mailbox: a whole read, its address, two more doors."""

    async def get_message(
        self,
        message_id: str,
        format: str = "full",
        fields: list[str] | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """The message, read whole (``EmailClientProtocol.get_message``)."""
        ...

    async def get_own_address(self) -> str | None:
        """The mailbox's own address (``EmailClientProtocol.get_own_address``)."""
        ...


@dataclass(slots=True)
class Analysed:
    """What one run did: counted for the metrics, opened for the register.

    Attributes:
        claimed: Mails claimed.
        sorted: Mails sorted.
        briefed: Mails briefed.
        read_failed: Mails whose read failed (an attempt counted).
        sort_failed: Sorts that failed.
        brief_failed: Briefs that failed.
        defects: Steps that failed in a way nothing classified.
        gone: Mails their provider no longer finds, marked left.
        stopped: Why the run stopped before its mails were done, if it did.
        purged: Rows left past the grace period, deleted.
        opened: The register's sections the run opened.
        unread: Those whose read failed.
    """

    claimed: int = 0
    sorted: int = 0
    briefed: int = 0
    read_failed: int = 0
    sort_failed: int = 0
    brief_failed: int = 0
    defects: int = 0
    gone: int = 0
    stopped: StopReason | None = None
    purged: int = 0
    opened: frozenset[str] = frozenset()
    unread: frozenset[str] = frozenset()

    @property
    def more(self) -> bool:
        """Whether the run ended on its bound, more mails perhaps due."""
        return self.stopped is None and self.claimed >= MAIL_ANALYSIS_ROWS_PER_RUN

    def count_failure(self, step: FailedStep) -> None:
        """Count one failed step."""
        if step == "read":
            self.read_failed += 1
        elif step == "sort":
            self.sort_failed += 1
        else:
            self.defects += 1


@dataclass(frozen=True, slots=True)
class _Person:
    """Who reads the table, as a run needs to know them."""

    user_id: UUID
    name: str
    language: str
    zone: ZoneInfo
    attachment_text: bool


def retry_at(attempts: int, now: datetime) -> datetime | None:
    """When a step that failed ``attempts`` times before this one may be tried again.

    Args:
        attempts: The failures counted before this one.
        now: The instant of this failure.

    Returns:
        The instant of the next attempt, or None when this failure was the last allowed.
    """
    if attempts + 1 >= MAIL_ANALYSIS_ATTEMPTS_MAX:
        return None
    delays = MAIL_ANALYSIS_RETRY_MINUTES
    return now + timedelta(minutes=delays[min(attempts, len(delays) - 1)])


def _bill_of(record: AnalysisRecord) -> Bill | None:
    if record.bill is None:
        return None
    return Bill(
        merchant=record.bill.merchant,
        subject=record.bill.subject,
        direction=record.bill.direction,
        amount=record.bill.amount,
        currency=record.bill.currency,
        recurrence=record.bill.recurrence,
        payment=record.bill.payment,
    )


def sorted_of(row: ClaimedRow) -> SortedMail | None:
    """The sort a row holds, read back from its columns and its record; None when it holds none.

    The settlement flags (``*_settled``, ``*_refused``) are the sort's report of what its rules
    changed at the time: they are not kept, and a sort read back reports nothing.

    Args:
        row: A row that holds a sort: due for its brief (``sorted``), or due for its sort again
            with the analysis it had (a complete re-analysis).

    Returns:
        The sort, or None when the row holds no record this version can read.
    """
    record = open_record(row.analysis_encrypted) if row.analysis_encrypted else None
    if record is None or row.nature is None or row.priority is None:
        return None
    return SortedMail(
        nature=row.nature,
        priority=row.priority,
        summary=record.summary,
        deadline=row.deadline_on,
        needs=tuple(record.needs),
        items=tuple(item.item() for item in record.items),
        event_start=record.event_start,
        event_on=record.event_on or day_of(record.event_start),
        event_was=record.event_was_at or record.event_was_on,
        bill=_bill_of(record),
        amount_refused=False,
        copy_settled=False,
        pay_settled=False,
        start_refused=False,
        label=record.label.chosen() if record.label is not None else None,
    )


def _settlement(
    status: MailAnalysisStatus,
    sorted_mail: SortedMail,
    record: AnalysisRecord,
    *,
    attempts: int = 0,
    retry: datetime | None = None,
    code: str | None = None,
) -> Settlement:
    return Settlement(
        status=status,
        nature=sorted_mail.nature,
        priority=sorted_mail.priority,
        deadline_on=sorted_mail.deadline,
        event_on=sorted_mail.event_on,
        event_was_on=day_of(sorted_mail.event_was),
        analysis_encrypted=seal_record(record),
        attempts=attempts,
        retry_at=retry,
        error_code=code,
    )


async def read_own_labels(opened: ActiveClient, user_id: UUID) -> OwnLabels:
    """The person's own labels — Gmail's — or folders, read through the Tools' reading.

    Asked once per run, and only by a run that sorts a mail: what a sort may propose a mail be
    filed under (owner request 2026-12-12). Kept an hour per mailbox (``labels_cache``): a
    listing is one request for Gmail and iCloud, about ten for Outlook, which walks its folders.

    Args:
        opened: The person's open mailbox.
        user_id: Whose mailbox.

    Returns:
        The labels, bounded.

    Raises:
        Exception: The listing's own failure (the run then proposes none).
    """

    async def live() -> OwnLabels:
        folders, _complete = await own_folders(opened)
        return own_labels_of(folders, kind=label_kind_of(opened.connector_type))

    return await remembered_labels(user_id, source_of(opened), live)


async def _no_labels() -> OwnLabels:
    """A run told of no label (a bench, a narrow test): it proposes none."""
    return NO_LABELS


class _Run:
    """One run's mails, claimed and analysed a few at a time on one open mailbox."""

    def __init__(
        self,
        person: _Person,
        mailbox: AnalysedMailbox,
        source: MailSource,
        *,
        tokens: BaseCallbackHandler,
        spent: Callable[[], Awaitable[None]],
        clock: Clock,
        read_labels: Callable[[], Awaitable[OwnLabels]] = _no_labels,
    ) -> None:
        self.person = person
        self.mailbox = mailbox
        self.source = source
        self.tokens = tokens
        self.spent = spent
        self.clock = clock
        self.token = uuid4()
        self.outcome = Analysed()
        self.reader = ContextReader(
            person.user_id, zone=person.zone, today=clock().astimezone(person.zone).date()
        )
        #: Rows claimed and not written yet: released when the run ends, whatever its end.
        self.held: set[UUID] = set()
        #: Rows whose sort this run paid for and wrote, the claim kept for their brief.
        self._kept: set[UUID] = set()
        self._left = MAIL_ANALYSIS_ROWS_PER_RUN
        self._address: str | None = None
        self._address_lock = asyncio.Lock()
        self._read_labels = read_labels
        self._labels: OwnLabels | None = None
        self._labels_lock = asyncio.Lock()

    def _stop(self, reason: StopReason) -> None:
        if self.outcome.stopped is None:
            self.outcome.stopped = reason

    async def _claim(self) -> ClaimedRow | None:
        """The next due mail, claimed for this run, the newest first; None: nothing more."""
        if self.outcome.stopped is not None or self._left <= 0:
            return None
        self._left -= 1
        now = self.clock()
        async with get_db_context() as db:
            rows = await MailAnalysisItemRepository(db).claim_due(
                self.person.user_id,
                self.source,
                token=self.token,
                now=now,
                stale_before=now - timedelta(minutes=MAIL_ANALYSIS_CLAIM_STALE_MINUTES),
                limit=1,
            )
        if not rows:
            self._left = 0
            return None
        self.held.add(rows[0].id)
        self.outcome.claimed += 1
        return rows[0]

    async def _write(
        self,
        row: ClaimedRow,
        write: Callable[[MailAnalysisItemRepository, datetime], Awaitable[bool]],
        *,
        keep: bool = False,
    ) -> bool:
        """One write on a claimed row, conditioned on its claim; the row is then let go.

        Args:
            row: The claimed row.
            write: The repository call, given the repository and the instant.
            keep: The write keeps the claim for a next step: the row stays held.

        Returns:
            Whether it was written (False: another run took the row over).
        """
        async with get_db_context() as db:
            written = await write(MailAnalysisItemRepository(db), self.clock())
        if not (keep and written):
            self.held.discard(row.id)
        if not written:
            # Another run took the row over: what this one found is not written (ADR-263).
            logger.info("mail_analysis_claim_lost")
        return written

    def _attempts(self, row: ClaimedRow) -> int:
        """The failed calls of the step now due: none yet for a sort this run just wrote."""
        return 0 if row.id in self._kept else row.attempts

    def _holds_sort(self, row: ClaimedRow) -> bool:
        """Whether the row holds a sort to show once its next step will not come: the sort its
        brief awaits, or the analysis a complete re-analysis was asked to replace — a
        re-analysis that cannot be done leaves the analysis there was."""
        if row.id in self._kept:
            return True
        return sorted_of(row) is not None

    async def _fail(self, row: ClaimedRow, code: str, *, step: FailedStep) -> None:
        """Count a failed attempt of the row's step: tried again later, or no more."""
        self.outcome.count_failure(step)
        retry = retry_at(self._attempts(row), self.clock())
        # A row holding its sort shows that sort once no attempt is left; any other is failed.
        exhausted = MailAnalysisStatus.READY if self._holds_sort(row) else MailAnalysisStatus.FAILED
        await self._write(
            row,
            lambda items, now: items.fail(
                row.id, self.token, code=code, now=now, retry_at=retry, exhausted=exhausted
            ),
        )

    async def _keep_sort(self, row: ClaimedRow, sorted_mail: SortedMail) -> bool:
        """Write a sort just paid for at once, its brief due, the claim kept for that brief.

        Returns:
            Whether it was written (False: another run took the row over; it stops here).
        """
        record = recorded(sorted_mail, None, _UNREAD_SENDER)
        settlement = _settlement(MailAnalysisStatus.SORTED, sorted_mail, record)
        kept = await self._write(
            row,
            lambda items, now: items.record_step(row.id, self.token, settlement, now=now),
            keep=True,
        )
        if kept:
            self._kept.add(row.id)
        return kept

    async def _own_address(self) -> str:
        """The mailbox's own address, read once; "" when it cannot be (the addressing unknown)."""
        async with self._address_lock:
            if self._address is None:
                try:
                    self._address = (await self.mailbox.get_own_address() or "").strip()
                except Exception as failure:  # noqa: BLE001 — an unknown address is « not known »
                    logger.info(
                        "mail_analysis_own_address_unread", error_type=type(failure).__name__
                    )
                    self._address = ""
            return self._address

    async def _own_labels(self) -> OwnLabels:
        """The person's own labels, read once per run; none when they cannot be."""
        async with self._labels_lock:
            if self._labels is None:
                try:
                    self._labels = await self._read_labels()
                except Exception as failure:  # noqa: BLE001 — no label is « nothing proposed »
                    logger.info("mail_analysis_labels_unread", error_type=type(failure).__name__)
                    self._labels = NO_LABELS
            return self._labels

    async def _mail(self, row: ClaimedRow) -> dict[str, Any] | None:
        """The mail read whole; None when it could not be (written on the row, or the run stops)."""
        try:
            raw = await self.mailbox.get_message(row.message_id)
        except Exception as failure:  # noqa: BLE001 — classified by its type, never its words
            code, _facts = classify_provider_failure(failure, act=False)
            if code == ITEM_GONE:
                self.outcome.gone += 1
                await self._write(
                    row, lambda items, now: items.mark_left_claimed(row.id, self.token, now=now)
                )
                return None
            self.reader.note(MAIL, failed=True)
            logger.warning(
                "mail_analysis_mail_unread", code=code, error_type=type(failure).__name__
            )
            if code in _MAILBOX_REFUSALS:
                self._stop("mailbox")
            else:
                await self._fail(row, code, step="read")
            return None
        self.reader.note(MAIL, failed=False)
        return raw

    async def _document(
        self, message_id: str, listed: Sequence[MailAttachment]
    ) -> DocumentText | None:
        """The first document's text, when the person and the operator both read them."""
        if not (self.person.attachment_text and settings.mail_analysis_attachment_text_enabled):
            return None
        document = first_document(listed)
        return await read_document(self.mailbox, message_id, document) if document else None

    async def _framed(
        self, row: ClaimedRow, raw: Mapping[str, Any], conversation: Section[str]
    ) -> tuple[MailForModel, SortContext]:
        """The mail as a model reads it, and what the code knows around it."""
        zone, now = self.person.zone, self.clock()
        listed = attachments_of(raw, self.source.provider)
        mail = mail_for_model(
            raw,
            message_id=row.message_id,
            sent=wall_stamp(row.received_at, zone),
            attachments=attachment_facts(listed),
            document=await self._document(row.message_id, listed),
        )
        context = SortContext(
            reader_name=self.person.name,
            language=self.person.language,
            today=now.astimezone(zone).date(),
            now=now_words(now, zone),
            addressing=addressing(
                str(raw.get("to") or ""), str(raw.get("cc") or ""), await self._own_address()
            ),
            conversation=conversation,
            # The labels the mail wears: a proposal is never one of them.
            applied=frozenset(str(label) for label in raw.get("labelIds") or ()),
        )
        return mail, context

    async def _sorted(
        self, row: ClaimedRow, mail: MailForModel, context: SortContext
    ) -> SortedMail | None:
        """The row's sort: the one it holds when its brief is due, else asked of the model."""
        if row.status is MailAnalysisStatus.SORTED and (kept := sorted_of(row)) is not None:
            return kept
        # The person's labels are read only when a model is asked: a brief alone needs none.
        context = replace(context, labels=await self._own_labels())
        try:
            answer = await sort_mail(mail, context, user_id=self.person.user_id, tokens=self.tokens)
        except UsageLimitExceededError:
            self._stop("ceiling")  # nothing was asked; the row is released, still due
            return None
        except Exception as failure:  # noqa: BLE001 — a model that failed is said, never a crash
            logger.warning("mail_analysis_sort_failed", error_type=type(failure).__name__)
            await self._fail(row, MailAnalysisError.NO_ANSWER, step="sort")
            return None
        self.outcome.sorted += 1
        return answer

    async def _settle(
        self,
        row: ClaimedRow,
        status: MailAnalysisStatus,
        sorted_mail: SortedMail,
        record: AnalysisRecord,
        *,
        attempts: int = 0,
        retry: datetime | None = None,
        code: str | None = None,
    ) -> None:
        settlement = _settlement(
            status, sorted_mail, record, attempts=attempts, retry=retry, code=code
        )
        await self._write(
            row, lambda items, now: items.settle(row.id, self.token, settlement, now=now)
        )

    async def _brief(
        self,
        row: ClaimedRow,
        mail: MailForModel,
        context: SortContext,
        sorted_mail: SortedMail,
        known: MailContext,
    ) -> None:
        """Brief the mail and write it; a brief that fails keeps the sort (see the module)."""
        sender = known.sender.sender
        try:
            briefed = await brief_mail(
                mail, context, sorted_mail, known, user_id=self.person.user_id, tokens=self.tokens
            )
        except UsageLimitExceededError:
            self._stop("ceiling")
            # The sort is paid for and kept; its brief is due again once the ceiling lifts.
            await self._settle(
                row,
                MailAnalysisStatus.SORTED,
                sorted_mail,
                recorded(sorted_mail, None, sender),
                attempts=self._attempts(row),
            )
            return
        except Exception as failure:  # noqa: BLE001 — a model that failed is said, never a crash
            logger.warning("mail_analysis_brief_failed", error_type=type(failure).__name__)
            self.outcome.brief_failed += 1
            attempts = self._attempts(row)
            retry = retry_at(attempts, self.clock())
            # Past its attempts the row shows its sort alone; until then the brief is due again.
            await self._settle(
                row,
                MailAnalysisStatus.SORTED if retry else MailAnalysisStatus.READY,
                sorted_mail,
                recorded(sorted_mail, None, sender),
                attempts=attempts + 1,
                retry=retry,
                code=MailAnalysisError.NO_ANSWER,
            )
            return
        self.outcome.briefed += 1
        if briefed.fallback is not None:
            # A fact, never the words (ADR-317): why the sort's summary stands.
            logger.info("mail_analysis_brief_summary_fallback", reason=briefed.fallback.value)
        await self._settle(
            row, MailAnalysisStatus.READY, sorted_mail, recorded(sorted_mail, briefed, sender)
        )

    async def analyse(self, row: ClaimedRow) -> None:
        """One claimed mail's due step, written on its row (see the module)."""
        raw = await self._mail(row)
        if raw is None:
            return
        # What a reply answers is read before it is sorted, once: its brief reads the same lines.
        conversation = await read_conversation(self.reader, self.mailbox, raw)
        mail, context = await self._framed(row, raw, conversation)
        sorted_mail = await self._sorted(row, mail, context)
        if sorted_mail is None:
            return
        if sorted_mail.nature in SILENT_NATURES:
            record = recorded(sorted_mail, None, _UNREAD_SENDER)
            await self._settle(row, MailAnalysisStatus.READY, sorted_mail, record)
            return
        # A sort just answered is written before anything is read around the mail: paid for
        # once, never again whatever follows, and shown meanwhile.
        if row.status is MailAnalysisStatus.PENDING and not await self._keep_sort(row, sorted_mail):
            return
        known = await read_context(
            self.reader,
            raw,
            sorted_mail,
            thread=conversation,
            own_address=await self._own_address(),
        )
        if not known.briefable:
            record = recorded(sorted_mail, None, known.sender.sender)
            await self._settle(row, MailAnalysisStatus.READY, sorted_mail, record)
            return
        await self._brief(row, mail, context, sorted_mail, known)

    async def _worker(self) -> None:
        while (row := await self._claim()) is not None:
            try:
                await self.analyse(row)
            except Exception as failure:  # noqa: BLE001 — a defect is counted, never paid again
                logger.error("mail_analysis_row_failed", error_type=type(failure).__name__)
                await self._fail_or_hold(row)
            await self.spent()

    async def _fail_or_hold(self, row: ClaimedRow) -> None:
        """Count an unclassified failure on the row; when even that fails, keep it held."""
        try:
            await self._fail(row, MailAnalysisError.UNEXPECTED, step="defect")
        except Exception as failure:  # noqa: BLE001 — released with the run, or taken over
            logger.error("mail_analysis_row_unwritten", error_type=type(failure).__name__)

    async def drain(self) -> None:
        """Analyse the due mails, a few at a time, then release what was not finished.

        Raises:
            asyncio.CancelledError: The run was cancelled; its claims were released first.
        """
        try:
            async with asyncio.TaskGroup() as group:
                for _ in range(MAIL_ANALYSIS_ROWS_CONCURRENCY):
                    group.create_task(self._worker())
        finally:
            await self._release_held()

    async def _release_held(self) -> None:
        """Give back the rows claimed and not written, through a cancellation too."""
        if not self.held:
            return
        held = list(self.held)

        async def release() -> None:
            async with get_db_context() as db:
                await MailAnalysisItemRepository(db).release(held, self.token, now=self.clock())

        cancelled = await write_through_cancellation(
            release, attempts=3, label="mail_analysis_release"
        )
        self.held.clear()
        if cancelled:
            raise asyncio.CancelledError


async def _person(user_id: UUID) -> _Person | None:
    """Who reads the table, or None when their analysis must not run (off, inactive)."""
    async with get_db_context() as db:
        preferences = await MailAnalysisPreferencesRepository(db).of(user_id)
        user = await db.get(User, user_id)
    if preferences is None or not preferences.enabled or user is None:
        return None
    if not user.is_active or user.deleted_at is not None:
        return None
    return _Person(
        user_id=user_id,
        name=(user.full_name or "").strip(),
        language=normalize_language(user.language),
        zone=resolve_user_timezone(user),
        attachment_text=preferences.attachment_text_enabled,
    )


async def _anything_due(user_id: UUID, now: datetime) -> bool:
    stale_before = now - timedelta(minutes=MAIL_ANALYSIS_CLAIM_STALE_MINUTES)
    async with get_db_context() as db:
        return await MailAnalysisItemRepository(db).any_due(
            user_id, now=now, stale_before=stale_before
        )


async def _purge(user_id: UUID, now: datetime) -> int:
    async with get_db_context() as db:
        return await MailAnalysisItemRepository(db).purge_left(
            user_id, before=now - timedelta(days=MAIL_ANALYSIS_LEFT_GRACE_DAYS)
        )


async def analyse_due(
    user_id: UUID,
    *,
    tokens: BaseCallbackHandler,
    spent: Callable[[], Awaitable[None]],
    clock: Clock = _utc_now,
) -> Analysed:
    """Analyse the person's due mails once (see the module).

    Args:
        user_id: The person.
        tokens: What records every model call's tokens: the run's accounting.
        spent: Commits what the run spent so far, so both ceilings read it (after each mail).
        clock: The run's clock.

    Returns:
        What the run did. A step that failed never raises.

    Raises:
        asyncio.CancelledError: The run was cancelled; its claims were released first.
    """
    person = await _person(user_id)
    if person is None:
        return Analysed()
    outcome = Analysed(purged=await _purge(user_id, clock()))
    if not await _anything_due(user_id, clock()):
        return outcome
    if await spend_blocked(user_id):
        outcome.stopped = "ceiling"
        return outcome
    async with opening(open_active_client(MAILBOX_CATEGORY, user_id)) as opened:
        if not isinstance(opened, ActiveClient):
            outcome.stopped = "mailbox"
            return outcome
        run = _Run(
            person,
            opened.client,
            source_of(opened),
            tokens=tokens,
            spent=spent,
            clock=clock,
            read_labels=partial(read_own_labels, opened, person.user_id),
        )
        await run.drain()
    run.outcome.purged = outcome.purged
    run.outcome.opened = frozenset(run.reader.opened)
    run.outcome.unread = frozenset(run.reader.failed)
    return run.outcome


__all__ = [
    "AnalysedMailbox",
    "Analysed",
    "Clock",
    "FailedStep",
    "StopReason",
    "analyse_due",
    "retry_at",
    "sorted_of",
]

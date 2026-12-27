"""The sweep of LIA's own mailbox: what arrived is recorded, the rest moved to the trash.

Every connected mailbox, one after the other, on the scheduler leader (spec 2026-12-23,
§3 to §5). For one mailbox:

1. the position and the account's verified address are read, in one short session;
2. the mailbox says what arrived since that position (``lia_mailbox.mailbox``) — the
   ledger is asked which of those it already holds, so nothing is read twice;
3. each new arrival is read as its headers and judged (``lia_mailbox.authorship``): the
   person's own waits for its turn; anything else is set aside with its reason;
4. the rows are written and the position moved in ONE transaction — the position only
   when everything the read listed is recorded (or gone), so a flood is read at the
   sweep's pace, an arrival a read failed on is tried again, and nothing is skipped. The
   transaction holds the account's row, then the mailbox's connector, in the order an
   unlink takes them: a mailbox disconnected since the read is written nothing, and a
   disconnection waits for these rows, then removes them with the rest;
5. what was set aside is moved to the mailbox's trash — AFTER its row is committed, the
   row saying it only once the provider said it;
6. the account's oldest waiting e-mail is answered (``lia_mailbox_answers``): one turn
   per account and per pass.

No session is open while the provider is asked (ADR-304). The capability is read at
every pass and before every mailbox. A mailbox whose token is refused is left exactly
as it was found: its connector waits for its reconnection, its rows for the next sweep.

Provider calls of one pass and one mailbox: one history read when nothing arrived; one
read per new arrival; one more per e-mail moved to the trash; a position the provider no
longer keeps adds its profile and the pages of a bounded listing.

Each tick is counted by how it ended and timed like every scheduler job. The series an
alert reads exist at zero from this module's import — the job's registration, where the
deployment ships the mailbox, and nowhere else: a sweep that stalls is then a count that
stands still, and a deployment without the mailbox has no series to read (ADR-119).

Lives here, not in the domain: the turn an e-mail starts runs through the agents'
out-of-turn engine, which ``lia_mailbox`` must not import.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from http import HTTPStatus
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_LIA_MAILBOX_SWEEP
from src.core.exceptions import AuthenticationError, ConnectorAPIError, ExternalServiceError
from src.domains.connectors.active_client import ClientUnavailable, open_client_by_type
from src.domains.connectors.lia_mailbox_anchor import (
    MailboxAnchor,
    advance_anchor,
    hold_connection,
)
from src.domains.connectors.models import ConnectorType
from src.domains.lia_mailbox.accounts import NotSwept, SweptMailbox, mailbox_of, swept_accounts
from src.domains.lia_mailbox.authorship import AuthorReason, AuthorVerdict, judge_author
from src.domains.lia_mailbox.capability import mailbox_offered
from src.domains.lia_mailbox.mailbox import Arrival, MailboxClient, list_arrivals, read_arrival
from src.domains.lia_mailbox.models import ReceivedStatus
from src.domains.lia_mailbox.repository import (
    LiaMailboxMessageRepository,
    LiaMailboxSentRepository,
)
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)
from src.infrastructure.observability.metrics_lia_mailbox import (
    FAILED,
    GONE,
    MOVED,
    READ,
    REASON_NONE,
    lia_mailbox_arrivals_total,
    lia_mailbox_reads_total,
    lia_mailbox_sweep_passes_total,
    lia_mailbox_sweeps_total,
    lia_mailbox_trash_total,
)
from src.infrastructure.observability.series_at_zero import export_at_zero
from src.infrastructure.scheduler.lia_mailbox_answers import answer_one, tell_interrupted

logger = structlog.get_logger(__name__)

#: Past this many refusals in one mailbox and one pass the provider is not asked again:
#: one message it will not serve is skipped, a provider that serves nothing is left alone.
_REFUSALS_MAX: Final = 3
#: What the provider raises for one request it refuses or cannot answer.
_REFUSED: Final = (ConnectorAPIError, ExternalServiceError)


class PassOutcome(StrEnum):
    """How one tick of the sweep ended."""

    #: It ran to its end, whatever it found.
    COMPLETED = "completed"
    #: The capability is switched off: nobody was served, or no one after the switch.
    OFF = "off"
    #: It broke on a defect, raised to the scheduler.
    FAILED = "failed"


class SweepOutcome(StrEnum):
    """What came of one mailbox's sweep."""

    READ = "read"
    IDLE = "idle"
    UNAVAILABLE = "unavailable"
    UNVERIFIED = "unverified"
    NO_POSITION = "no_position"
    FAILED = "failed"


def _export_alerted_series() -> None:
    """Expose at zero every series an alert reads (run at import, ADR-119).

    ``increase()`` reads a difference: a series born with its first event never shows that
    event, and a sweep that never ended a tick since boot would be a series nobody sees.
    """
    export_at_zero(
        lia_mailbox_sweep_passes_total, outcome=(outcome.value for outcome in PassOutcome)
    )
    export_at_zero(lia_mailbox_sweeps_total, outcome=(outcome.value for outcome in SweepOutcome))
    # The reasons that say the provider wrote its verdict another way: its block, or a
    # stamp in it, no longer reads as measured.
    export_at_zero(
        lia_mailbox_arrivals_total,
        verdict=(AuthorVerdict.UNPROVEN.value,),
        reason=(
            AuthorReason.NO_GOOGLE_BLOCK.value,
            AuthorReason.UNKNOWN_BLOCK_HEADER.value,
            AuthorReason.UNREADABLE_STAMP.value,
        ),
    )


_export_alerted_series()


#: What comes of a mailbox its directory does not hand over.
_NOT_SWEPT: Final[Mapping[NotSwept, SweepOutcome]] = {
    NotSwept.NO_MAILBOX: SweepOutcome.UNAVAILABLE,
    NotSwept.UNVERIFIED: SweepOutcome.UNVERIFIED,
    NotSwept.NO_POSITION: SweepOutcome.NO_POSITION,
}


@dataclass(frozen=True, slots=True)
class SweepReport:
    """What one mailbox's sweep did.

    Attributes:
        outcome: What came of it.
        waiting: The person's e-mails recorded, waiting for their turn.
        set_aside: The e-mails recorded as not the person's to answer.
        unread: The arrivals a read failed on, left for the next sweep.
        trashed: The e-mails moved to the mailbox's trash.
    """

    outcome: SweepOutcome
    waiting: int = 0
    set_aside: int = 0
    unread: int = 0
    trashed: int = 0


def _now() -> datetime:
    """The sweep's clock (one seam, so a test pins the instant)."""
    return datetime.now(UTC)


async def run_lia_mailbox_sweep() -> None:
    """Run one tick of the sweep, counted by how it ended and timed like every job.

    Raises:
        Exception: The defect that broke the pass, once counted: the scheduler logs it.
    """
    started = time.perf_counter()
    try:
        outcome = await _sweep_every_mailbox()
    except Exception:
        lia_mailbox_sweep_passes_total.labels(outcome=PassOutcome.FAILED.value).inc()
        background_job_errors_total.labels(job_name=SCHEDULER_JOB_LIA_MAILBOX_SWEEP).inc()
        raise
    finally:
        background_job_duration_seconds.labels(job_name=SCHEDULER_JOB_LIA_MAILBOX_SWEEP).observe(
            time.perf_counter() - started
        )
    lia_mailbox_sweep_passes_total.labels(outcome=outcome.value).inc()


async def _sweep_every_mailbox() -> PassOutcome:
    """Sweep every connected mailbox, one after the other, and answer one e-mail of each.

    A switched-off capability serves no one; one mailbox's failure never stops the others.

    Returns:
        How the pass ended: at its end, or at the switch.
    """
    if not await mailbox_offered():
        return PassOutcome.OFF
    # Before anything waits again: what a dead worker left running is closed, and said.
    await tell_interrupted()
    async with get_db_context() as db:
        accounts = await swept_accounts(db)
    for user_id in accounts:
        if not await mailbox_offered():
            return PassOutcome.OFF
        try:
            report = await sweep_account(user_id)
        except Exception as exc:  # noqa: BLE001 - one mailbox never stops the sweep
            logger.exception(
                "lia_mailbox_sweep_failed", user_id=str(user_id), error_type=type(exc).__name__
            )
            report = SweepReport(SweepOutcome.FAILED)
        lia_mailbox_sweeps_total.labels(outcome=report.outcome.value).inc()
        try:
            await answer_one(user_id)
        except Exception as exc:  # noqa: BLE001 - one account never stops the pass
            logger.exception(
                "lia_mailbox_answer_step_failed",
                user_id=str(user_id),
                error_type=type(exc).__name__,
            )
    return PassOutcome.COMPLETED


async def sweep_account(user_id: UUID) -> SweepReport:
    """Read what arrived in one account's mailbox, record it, move the rest to the trash.

    Args:
        user_id: The account.

    Returns:
        What the sweep did.
    """
    now = _now()
    async with get_db_context() as db:
        mailbox = await mailbox_of(db, user_id)
    if isinstance(mailbox, NotSwept):
        return SweepReport(_NOT_SWEPT[mailbox])
    async with open_client_by_type(ConnectorType.GOOGLE_LIA_MAILBOX, user_id) as opened:
        if isinstance(opened, ClientUnavailable):
            return SweepReport(SweepOutcome.UNAVAILABLE)
        try:
            return await _swept(opened.client, mailbox, now)
        except AuthenticationError:
            # The client marked its connector: it waits for its reconnection.
            return SweepReport(SweepOutcome.UNAVAILABLE)
        except _REFUSED as exc:
            logger.warning(
                "lia_mailbox_read_refused", user_id=str(user_id), error_type=type(exc).__name__
            )
            return SweepReport(SweepOutcome.FAILED)


async def _swept(client: MailboxClient, mailbox: SweptMailbox, now: datetime) -> SweepReport:
    """The sweep of one open mailbox."""
    user_id = mailbox.user_id
    listing = await list_arrivals(
        client, mailbox.anchor, pages_max=settings.lia_mailbox_history_pages_max, now=now
    )
    async with get_db_context() as db:
        known = await LiaMailboxMessageRepository(db).known_ids(user_id, listing.message_ids)
    new_ids = [message_id for message_id in listing.message_ids if message_id not in known]
    batch = new_ids[: settings.lia_mailbox_messages_per_sweep]
    read = await _read(client, batch, now)
    # Everything the read listed is recorded or gone: the position may move past it. (A
    # refused token leaves its message unread, so it holds the position too.)
    caught_up = len(batch) == len(new_ids) and not read.unread
    waiting, set_aside = await _record(
        mailbox, read.arrivals, listing.resume if caught_up else None, now
    )
    trashed = 0 if read.revoked else await _move_to_trash(client, user_id, now)
    return SweepReport(
        _outcome(read, did=bool(waiting or set_aside or trashed)),
        waiting,
        set_aside,
        read.unread,
        trashed,
    )


def _outcome(read: _Read, *, did: bool) -> SweepOutcome:
    """What came of a sweep that read its mailbox.

    Args:
        read: What reading the arrivals gave.
        did: Whether an e-mail was recorded or moved.

    Returns:
        ``unavailable`` once the token was refused; ``read`` when something was recorded
        or moved; ``failed`` when the only thing that happened is a refused read.
    """
    if read.revoked:
        return SweepOutcome.UNAVAILABLE
    if did:
        return SweepOutcome.READ
    return SweepOutcome.FAILED if read.unread else SweepOutcome.IDLE


@dataclass(frozen=True, slots=True)
class _Read:
    """What reading a batch of arrivals gave.

    Attributes:
        arrivals: The messages read.
        unread: How many a read failed on.
        revoked: Whether the mailbox's token was refused meanwhile.
    """

    arrivals: Sequence[Arrival]
    unread: int
    revoked: bool


async def _read(client: MailboxClient, message_ids: Sequence[str], now: datetime) -> _Read:
    """Read each arrival of a batch; a refusal skips one message, never the batch.

    Args:
        client: The mailbox's client.
        message_ids: The arrivals to read, oldest first.
        now: The instant of the sweep.

    Returns:
        The messages read, and how many were left for the next sweep: those a read was
        refused for, and those not tried once the provider refused too often or the
        token was refused.
    """
    arrivals: list[Arrival] = []
    refused = 0
    for position, message_id in enumerate(message_ids):
        left = len(message_ids) - position
        try:
            arrival = await read_arrival(client, message_id, now=now)
        except AuthenticationError:
            return _Read(arrivals, unread=refused + left, revoked=True)
        except _REFUSED:
            lia_mailbox_reads_total.labels(outcome=FAILED).inc()
            refused += 1
            if refused >= _REFUSALS_MAX:
                return _Read(arrivals, unread=refused + left - 1, revoked=False)
            continue
        lia_mailbox_reads_total.labels(outcome=READ if arrival else GONE).inc()
        if arrival is not None:
            arrivals.append(arrival)
    return _Read(arrivals, unread=refused, revoked=False)


async def _record(
    mailbox: SweptMailbox,
    arrivals: Sequence[Arrival],
    resume: MailboxAnchor | None,
    now: datetime,
) -> tuple[int, int]:
    """Write what was read and move the position, in one transaction.

    Args:
        mailbox: The mailbox swept: the position this sweep read from, and its owner's
            address, which a sender is judged against.
        arrivals: The messages read.
        resume: The position to keep, None to leave it where it is.
        now: The instant of the sweep.

    Returns:
        How many e-mails of the person's were recorded, and how many were set aside.
    """
    read_from = mailbox.anchor.history_id
    # A mailbox that stands where it stood is written nothing: an idle sweep is a read.
    target = resume if resume is not None and resume.history_id != read_from else None
    if not arrivals and target is None:
        return 0, 0
    waiting = set_aside = 0
    async with get_db_context() as db:
        if not await hold_connection(db, mailbox.user_id, mailbox.connector_id):
            # Disconnected since this sweep read it: its rows went with the connection,
            # and a later one must not start with e-mails that arrived before it.
            return 0, 0
        for arrival in arrivals:
            verdict = await _record_one(db, mailbox, arrival, now)
            if verdict is AuthorVerdict.PERSON:
                waiting += 1
            elif verdict is not None:
                set_aside += 1
        if target is not None:
            await advance_anchor(db, mailbox.connector_id, expected=read_from, to=target)
    return waiting, set_aside


async def _record_one(
    db: AsyncSession, mailbox: SweptMailbox, arrival: Arrival, now: datetime
) -> AuthorVerdict | None:
    """Judge one arrival and write its row.

    Args:
        db: The transaction the sweep records in.
        mailbox: The mailbox swept.
        arrival: The message read.
        now: The instant of the sweep.

    Returns:
        Whose message it is, once its row is written; None when another read recorded
        it meanwhile — its first judgement stands, and nothing is counted twice.
    """
    authorship = judge_author(arrival.headers, owner_address=mailbox.owner_address)
    theirs = authorship.verdict is AuthorVerdict.PERSON
    # Only the person's own reply is bound to the e-mail of LIA's it answers.
    answered = (
        await LiaMailboxSentRepository(db).named_by(mailbox.user_id, arrival.answered_ids)
        if theirs
        else None
    )
    written = await LiaMailboxMessageRepository(db).record_received(
        mailbox.user_id,
        gmail_message_id=arrival.gmail_message_id,
        gmail_thread_id=arrival.gmail_thread_id,
        received_at=arrival.received_at,
        status=ReceivedStatus.PENDING if theirs else ReceivedStatus.DISCARDED,
        reason=authorship.reason,
        answers_sent_id=answered.id if answered else None,
        now=now,
    )
    if not written:
        return None
    lia_mailbox_arrivals_total.labels(
        verdict=authorship.verdict.value,
        reason=authorship.reason.value if authorship.reason else REASON_NONE,
    ).inc()
    return authorship.verdict


async def _move_to_trash(client: MailboxClient, user_id: UUID, now: datetime) -> int:
    """Move to the trash what was set aside and is not there yet; say it once it is.

    The rows were committed before: a move that fails leaves its row unsaid, and the
    next sweep moves it again — moving a message already in the trash changes nothing.

    Args:
        client: The mailbox's client.
        user_id: The account.
        now: The instant of the sweep.

    Returns:
        How many e-mails were moved (or found gone).
    """
    async with get_db_context() as db:
        owed = await LiaMailboxMessageRepository(db).untrashed(
            user_id, limit=settings.lia_mailbox_messages_per_sweep
        )
    moved: list[UUID] = []
    refusals = 0
    for row in owed:
        try:
            await client.trash_email(row.gmail_message_id)
        except AuthenticationError:
            break
        except _REFUSED as refused:
            if refused.status_code != HTTPStatus.NOT_FOUND:
                lia_mailbox_trash_total.labels(outcome=FAILED).inc()
                refusals += 1
                if refusals >= _REFUSALS_MAX:
                    break
                continue
            # Deleted for good meanwhile: nothing is left to move.
            lia_mailbox_trash_total.labels(outcome=GONE).inc()
        else:
            lia_mailbox_trash_total.labels(outcome=MOVED).inc()
        moved.append(row.id)
    if moved:
        async with get_db_context() as db:
            messages = LiaMailboxMessageRepository(db)
            for message_id in moved:
                await messages.mark_trashed(message_id, now=now)
    return len(moved)


__all__ = ["SweepOutcome", "SweepReport", "run_lia_mailbox_sweep", "sweep_account"]

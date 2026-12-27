"""An e-mail of the person's is answered: one per account and per pass (spec 2026-12-23, §5 to §8).

After a mailbox was swept, its account's OLDEST waiting e-mail runs a turn, as the person's
own words, and what the turn says leaves through the one send door:

1. the e-mail is CLAIMED (an owner token, this worker's boot) in one short transaction,
   unless the account ran its hour's worth of turns — its messages then wait, and the
   person is told once;
2. it is read whole and its author judged AGAIN, against the address the account holds
   NOW; a reply to one of LIA's e-mails is read under that e-mail's words;
3. the turn runs with no session open and no client held;
4. what the turn said leaves as every surface that draws no card reads it
   (``answer_markdown``): its answer, or the question it stopped on — asked alone, with
   the card of what it asks to confirm, answered by replying to it, and saying how long
   it waits;
5. the row is settled from that explicit result; then, the row written, a refusal or a
   failure is said in the e-mail's thread and the e-mail leaves the inbox. Neither can
   unsettle the row: a claim never stays running because a notice failed.

A reply to a question LIA asked resumes that question's turn, as the person's own words
alone, WHILE the discussion still waits for it — read before anything runs. Once it no
longer waits (answered in the app meanwhile, or the engine's wait for a question is over),
its reply is an ordinary message: nothing it would have confirmed is done, and what LIA
answers says first that the question had stopped waiting (played on a real mailbox,
2026-12-24: the turn asked again, with no word of why the question came back).

Nothing here runs a turn twice: a resumed turn that fails is said, like any other; a
claim whose worker died is closed ``interrupted`` by the ledger (``release_dead_turns``)
and the person told. A defect after the claim closes the row ``failed``, said when nothing
had left; a stop of the worker leaves it running, for that same recovery.

Lives here, not in the domain: the turn runs through the agents' engine, which
``lia_mailbox`` must not import.
"""

from __future__ import annotations

from collections.abc import Awaitable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID, uuid4

import structlog

from src.core.config import settings
from src.core.exceptions import AuthenticationError, ConnectorAPIError, ExternalServiceError
from src.core.i18n_draft_refusals import get_draft_refusal_message
from src.core.i18n_lia_mailbox import lia_mailbox_sentence, written_count, written_duration
from src.core.stream_codes import RUN_STOPPED_ERROR_CODE
from src.domains.agents.display.answer_text import answer_markdown
from src.domains.agents.utils.helpers import generate_run_id
from src.domains.channels.channel_files import FileRefusal, forget_files
from src.domains.connectors.active_client import ClientUnavailable, open_client_by_type
from src.domains.connectors.clients.email_compose import reply_subject
from src.domains.connectors.clients.google_lia_mailbox_client import (
    AnsweredMessage,
    GoogleLiaMailboxClient,
)
from src.domains.connectors.models import ConnectorType
from src.domains.lia_mailbox.accounts import NotSwept, SweptMailbox, mailbox_of
from src.domains.lia_mailbox.authorship import AuthorVerdict, judge_author
from src.domains.lia_mailbox.files import OutgoingFiles, outgoing_files, receive_mail_files
from src.domains.lia_mailbox.mailbox import (
    Arrival,
    MailboxClient,
    WholeMessage,
    read_arrival,
    read_whole,
)
from src.domains.lia_mailbox.models import (
    REASON_MAX_LENGTH,
    LiaMailboxSent,
    ReceivedStatus,
    SentKind,
)
from src.domains.lia_mailbox.repository import (
    REASON_INTERRUPTED,
    ClosedTurn,
    LiaMailboxMessageRepository,
    LiaMailboxSentRepository,
    release_dead_turns,
)
from src.domains.lia_mailbox.sending import SendRefusal, send_to_owner
from src.domains.lia_mailbox.usage_footer import UsageSentence, footer_of_run
from src.domains.lia_mailbox.words import (
    MessageTooLong,
    NotATurn,
    NothingSaid,
    answer_to_question,
    said_by_person,
)
from src.domains.shared.markdown_literal import markdown_literal
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_lia_mailbox import (
    REASON_NONE,
    REASON_TURN_FAILED,
    lia_mailbox_answer_delay_seconds,
    lia_mailbox_settled_total,
)
from src.infrastructure.scheduler.mailbox_turn_run import (
    MailboxTurnRequest,
    answer_wait_seconds,
    question_waits,
    run_mailbox_turn,
)
from src.infrastructure.scheduler.out_of_turn_run import (
    RunContext,
    RunOutcome,
    RunResult,
    TurnInterrupt,
    resolve_run_context,
)

__all__ = ["answer_one", "tell_interrupted"]

logger = structlog.get_logger(__name__)

#: The window the hourly ceiling of turns counts over.
_HOUR: Final = timedelta(hours=1)
#: What the provider raises for one request it refuses or cannot answer.
_REFUSED: Final = (ConnectorAPIError, ExternalServiceError)
#: The labels a settled e-mail loses: it is read, and it leaves the inbox.
_SETTLED_LEAVES: Final = ["INBOX", "UNREAD"]
#: The statuses that say LIA's reply left: what the delay to an answer is timed on.
_REPLIED: Final = frozenset({ReceivedStatus.ANSWERED, ReceivedStatus.ASKED})

#: Why an e-mail of the person's was not answered: codes kept with its row.
REASON_QUOTA: Final = "quota"
REASON_QUESTION_WAITING: Final = "question_waiting"
REASON_TOO_LONG: Final = "too_long"
REASON_NOTHING_SAID: Final = "nothing_said"
REASON_STOPPED: Final = "stopped"
REASON_GONE: Final = "gone"
REASON_ANSWER_UNSENT: Final = "answer_unsent"
REASON_NO_ANSWER: Final = "no_answer"
REASON_HOURLY_CAP: Final = "hourly_cap"
REASON_DEFECT: Final = "defect"
#: Its files could not all be received: this, then why (a ``FileRefusal``).
REASON_FILES: Final = "files_"

#: What the sender of an e-mail is told when its files are refused, as a key: one
#: sentence per refusal (every refusal has one in the six languages, tested).
FILES_REFUSED_NOTICE: Final[Mapping[FileRefusal, str]] = {
    refusal: f"notice_files_{refusal.value}" for refusal in FileRefusal
}


def _now() -> datetime:
    """The clock of this step (one seam, so a test pins the instant)."""
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class _Answered:
    """The e-mail of LIA's a message replies to, as its row says it."""

    sent_id: UUID
    gmail_message_id: str | None
    #: The turn to resume: set only while that e-mail is a question nobody answered.
    question_run_id: str | None
    #: That e-mail asked a question, answered since or not.
    was_a_question: bool = False


@dataclass(frozen=True, slots=True)
class _Claim:
    """One e-mail claimed for a turn."""

    message_id: UUID
    gmail_message_id: str
    #: When the mailbox received it: what LIA's reply is timed from.
    received_at: datetime
    token: UUID
    answered: _Answered | None
    mailbox: SweptMailbox
    context: RunContext


@dataclass(frozen=True, slots=True)
class _Thread:
    """Where a reply to the person's e-mail goes, and under which subject."""

    subject: str
    answering: AnsweredMessage


@dataclass(frozen=True, slots=True)
class _End:
    """How a claimed e-mail ends: its row, and what the person is told in its thread.

    Attributes:
        status: The row's status; None gives the e-mail back, to wait again.
        reason: Why it was not answered: a code.
        notice: The sentence the person is told, as a key; None for none.
        params: The values that sentence names.
        run_id: The turn that ran for it, when one did.
        thread: Where the notice goes; None when the e-mail could not be read.
        settles: The question of LIA's the e-mail answered — the turn ran on that
            answer —, settled in the transaction that writes the row.
        counted_as: The reason its counter names, when the row's is an engine's own
            code: a label is a closed vocabulary, an error code is not.
    """

    status: ReceivedStatus | None
    reason: str | None = None
    notice: str | None = None
    params: Mapping[str, object] = field(default_factory=dict)
    run_id: str | None = None
    thread: _Thread | None = None
    settles: UUID | None = None
    counted_as: str | None = None


_GIVEN_BACK: Final = _End(status=None)
_NO_FILE: Final = OutgoingFiles((), ())


@dataclass(frozen=True, slots=True)
class _Capped:
    """The account ran its hour's worth of turns.

    Attributes:
        waiting: The provider's id of the e-mail whose wait was just said for the first
            time — the person is told once —; None when it was said before, or nothing waits.
    """

    waiting: str | None


@dataclass(frozen=True, slots=True)
class _Read:
    """A person's e-mail, read.

    Attributes:
        said: Their words as a turn reads them: under the e-mail's subject, or under
            the message of LIA's it replies to.
        answer: Their own words alone, when the e-mail replies to a question LIA asked
            and says something; None otherwise.
        thread: Where a reply to it goes.
        files: The files it carried, stored as the chat stores an upload.
    """

    said: str
    answer: str | None
    thread: _Thread
    files: tuple[UUID, ...] = ()


def _thread_of(arrival: Arrival) -> _Thread:
    """Where a reply to a message goes."""
    return _Thread(
        subject=reply_subject(arrival.header("Subject")),
        answering=AnsweredMessage(
            thread_id=arrival.gmail_thread_id,
            message_id=arrival.header("Message-ID"),
            references=arrival.header("References"),
        ),
    )


def _answered_of(row: LiaMailboxSent | None) -> _Answered | None:
    """What a reply needs of the e-mail of LIA's it answers."""
    if row is None:
        return None
    is_question = row.kind is SentKind.QUESTION
    waits = is_question and row.question_settled_at is None
    return _Answered(row.id, row.gmail_message_id, row.run_id if waits else None, is_question)


# --- 1. the claim ------------------------------------------------------------------------


async def _claim(user_id: UUID, now: datetime) -> _Claim | _Capped | None:
    """Claim the account's oldest waiting e-mail, in one short transaction.

    Returns:
        The claim; that the hour's ceiling is reached; or None when nothing is to do.
    """
    async with get_db_context() as db:
        mailbox = await mailbox_of(db, user_id)
        if isinstance(mailbox, NotSwept):
            return None
        context = await resolve_run_context(db, user_id)
        if context is None:
            return None
        messages = LiaMailboxMessageRepository(db)
        if await messages.turns_since(user_id, now - _HOUR) >= settings.lia_mailbox_turns_per_hour:
            waiting = await messages.note_waiting(user_id, reason=REASON_HOURLY_CAP, now=now)
            return _Capped(waiting.gmail_message_id if waiting is not None else None)
        token = uuid4()
        row = await messages.claim_next(user_id, token=token, now=now)
        if row is None:
            return None
        answered = (
            await db.get(LiaMailboxSent, row.answers_sent_id) if row.answers_sent_id else None
        )
        return _Claim(
            message_id=row.id,
            gmail_message_id=row.gmail_message_id,
            received_at=row.received_at,
            token=token,
            answered=_answered_of(answered),
            mailbox=mailbox,
            context=context,
        )


# --- 2. what the person said --------------------------------------------------------------


async def _words_answered(
    client: MailboxClient, answered: _Answered | None, now: datetime
) -> str | None:
    """The words of the e-mail of LIA's a reply answers, read back from LIA's mailbox."""
    if answered is None or answered.gmail_message_id is None:
        return None
    whole = await read_whole(client, answered.gmail_message_id, now=now)
    return whole.body if whole is not None else None


async def _read(claim: _Claim, now: datetime) -> _Read | _End:
    """Read the claimed e-mail whole, judge its author again, and say what they said.

    The files of an e-mail that runs a turn are stored while the mailbox is open: a
    provider's handle does not outlive the listing that named it.
    """
    user_id = claim.mailbox.user_id
    async with open_client_by_type(ConnectorType.GOOGLE_LIA_MAILBOX, user_id) as opened:
        if isinstance(opened, ClientUnavailable):
            return _GIVEN_BACK
        try:
            whole = await read_whole(opened.client, claim.gmail_message_id, now=now)
            if whole is None:
                return _End(ReceivedStatus.FAILED, REASON_GONE)
            quoted = await _words_answered(opened.client, claim.answered, now)
            read = _said(claim, whole, quoted)
            if isinstance(read, _End) or not whole.files:
                return read
            return await _with_files(opened.client, claim, whole, read)
        except (AuthenticationError, *_REFUSED) as exc:
            # The mailbox cannot be read now: the e-mail waits for the next pass.
            logger.warning(
                "lia_mailbox_answer_read_refused",
                user_id=str(user_id),
                error_type=type(exc).__name__,
            )
            return _GIVEN_BACK


def _said(claim: _Claim, whole: WholeMessage, quoted: str | None) -> _Read | _End:
    """Judge the author of an e-mail again, and say what they said. Pure."""
    # The account's address may have changed since the sweep recorded this e-mail.
    authorship = judge_author(whole.arrival.headers, owner_address=claim.mailbox.owner_address)
    if authorship.verdict is not AuthorVerdict.PERSON:
        return _End(ReceivedStatus.DISCARDED, authorship.reason)
    thread = _thread_of(whole.arrival)
    names = [file.filename for file in whole.files]
    try:
        said = said_by_person(
            subject=whole.arrival.header("Subject"), body=whole.body, answered=quoted, files=names
        )
    except NothingSaid:
        return _End(
            ReceivedStatus.REFUSED, REASON_NOTHING_SAID, "notice_nothing_said", thread=thread
        )
    except MessageTooLong as too_long:
        return _End(
            ReceivedStatus.REFUSED,
            REASON_TOO_LONG,
            "notice_too_long",
            {"max": written_count(too_long.bound, claim.context.language)},
            thread=thread,
        )
    return _Read(said=said, answer=_answer_of(claim, whole.body, names), thread=thread)


def _answer_of(claim: _Claim, body: str, files: Sequence[str]) -> str | None:
    """The person's own words, when their e-mail replies to a question LIA asked."""
    if claim.answered is None or claim.answered.question_run_id is None:
        return None
    try:
        return answer_to_question(body, files=files)
    except NotATurn:
        # No word of theirs answers it: the question goes on waiting.
        return None


async def _with_files(
    client: MailboxClient, claim: _Claim, whole: WholeMessage, read: _Read
) -> _Read | _End:
    """Store the files a person's e-mail carries; all of them, or the e-mail is refused.

    Raises:
        AuthenticationError: The mailbox's token was refused (none of the files is kept).
        ExternalServiceError: The mailbox cannot be reached now (none is kept).
    """
    received = await receive_mail_files(
        client, claim.gmail_message_id, whole.files, user_id=claim.mailbox.user_id
    )
    if not isinstance(received, FileRefusal):
        return replace(read, files=received)
    limit = written_count(settings.attachments_max_per_message, claim.context.language)
    return _End(
        ReceivedStatus.REFUSED,
        f"{REASON_FILES}{received.value}",
        FILES_REFUSED_NOTICE[received],
        {"limit": limit} if received is FileRefusal.TOO_MANY else {},
        thread=read.thread,
    )


# --- 3. the turn ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Ran:
    """The turn an e-mail ran.

    Attributes:
        result: How it ended.
        run_id: The run it is filed under.
        resumed: It resumed the question LIA had asked by e-mail.
        question_gone: The e-mail replied to a question that no longer waited: it ran as a
            new message, and what answers it says so first.
    """

    result: RunResult
    run_id: str
    resumed: bool
    question_gone: bool


async def _turn(claim: _Claim, read: _Read) -> _Ran:
    """Run the e-mail's turn.

    A reply to a question LIA asked by e-mail RESUMES the turn that asked, on the
    person's own words alone, while the discussion still waits for that very question —
    read before anything runs, never learnt from an attempt that failed. A question that
    no longer waits (its wait is over, or it was answered meanwhile) is settled, and its
    reply is an ordinary message — which the person is told, since it confirmed nothing.

    Returns:
        The turn, as it ran.
    """
    user_id = claim.mailbox.user_id
    answered = claim.answered
    asked_on = answered.question_run_id if answered is not None else None
    # A question its row says settled no longer waits either.
    gone = answered is not None and answered.was_a_question and asked_on is None
    if asked_on is not None and not await question_waits(user_id, asked_on):
        await _settle_question(claim)
        asked_on, gone = None, True
    if asked_on is not None and read.answer is not None:
        run_id, prompt, resumes = asked_on, read.answer, True
    else:
        run_id, prompt, resumes = generate_run_id(), read.said, False
    result = await run_mailbox_turn(
        MailboxTurnRequest(
            user_id=user_id,
            message_id=claim.message_id,
            prompt=prompt,
            context=claim.context,
            run_id=run_id,
            resumes_question=resumes,
            attachment_ids=read.files,
        )
    )
    if read.files and result.attempts == 0:
        # No attempt was made: nothing read its files, and the pass that answers this
        # e-mail stores them again. What no turn read is not kept (best effort).
        await forget_files(read.files, user_id=user_id)
    return _Ran(result, run_id, resumes, gone)


async def _settle_question(claim: _Claim) -> None:
    """Say the question an e-mail replies to is no longer waiting for an answer."""
    if claim.answered is None:
        return
    async with get_db_context() as db:
        await LiaMailboxSentRepository(db).settle_question(claim.answered.sent_id, now=_now())


# --- 4. what leaves, and the row ------------------------------------------------------------


def _failed(result: RunResult, run_id: str) -> _End:
    """How a turn that failed ends its e-mail."""
    if result.error_code == RUN_STOPPED_ERROR_CODE:
        # The person stopped it from the app: they know.
        return _End(ReceivedStatus.FAILED, REASON_STOPPED, run_id=run_id)
    code = (result.error_code or RunOutcome.FAILED.value)[:REASON_MAX_LENGTH]
    return _End(
        ReceivedStatus.FAILED,
        code,
        "notice_failed",
        run_id=run_id,
        counted_as=REASON_TURN_FAILED,
    )


async def _made_files(result: RunResult, user_id: UUID) -> OutgoingFiles:
    """The files the turn made, as its e-mail carries them: within what the mailbox takes."""
    return await outgoing_files(
        result.made_files,
        user_id=user_id,
        max_bytes=GoogleLiaMailboxClient.OUTGOING_FILE_MAX_BYTES,
    )


def _how_to_answer(asked: TurnInterrupt, language: str) -> str:
    """How a question is answered and how long it waits — or, once what it asks can no longer
    be confirmed, what a late answer would read: said before the person writes it."""
    wait = answer_wait_seconds(asked.drafts, now=_now())
    if not wait:
        return get_draft_refusal_message("EXPIRED", language)
    return lia_mailbox_sentence("answer_by_reply", language, wait=written_duration(wait, language))


def _body(
    words: str,
    made: OutgoingFiles,
    *,
    asked: TurnInterrupt | None,
    gone: bool,
    language: str,
) -> str:
    """What the e-mail says: that the question it replies to had stopped waiting, when it
    had; the turn's words; how a question is answered and how long it waits; and the files
    it made that the e-mail could not carry — named, with where they are."""
    parts = [lia_mailbox_sentence("question_no_longer_waited", language)] if gone else []
    parts.append(words)
    if asked is not None:
        parts.append(_how_to_answer(asked, language))
    if made.left:
        names = ", ".join(markdown_literal(name) for name in made.left)
        parts.append(lia_mailbox_sentence("files_left_in_app", language, names=names))
    return "\n\n".join(part for part in parts if part)


async def _reply(claim: _Claim, thread: _Thread, ran: _Ran) -> _End:
    """Send what the turn said — its answer with the files it made, or the question it
    stopped on —, told first when the e-mail replied to a question that no longer waited."""
    user_id = claim.mailbox.user_id
    language = claim.context.language
    result, run_id = ran.result, ran.run_id
    asked = result.interrupt
    # Read as every surface that draws no card reads it. A question is asked alone, with
    # the card of what it asks to confirm: what the turn wrote before it is no part of it.
    words = answer_markdown(asked.question if asked is not None else result.text).strip()
    # The files a turn made are its answer's: a question carries none.
    made = _NO_FILE if asked is not None else await _made_files(result, user_id)
    if not words and not (made.attached or made.left):
        # Nothing to send — and a question nobody can read is never « confirmed by reply ».
        return _End(ReceivedStatus.FAILED, REASON_NO_ANSWER, "notice_failed", run_id=run_id)
    body = _body(words, made, asked=asked, gone=ran.question_gone, language=language)
    # An answer states its turn's total; a question leaves while its turn waits.
    said = UsageSentence.ANSWER if asked is None else UsageSentence.TURN_AT_SEND
    footer = await footer_of_run(user_id, run_id, language=language, sentence=said)
    async with get_db_context() as db:
        held = await LiaMailboxMessageRepository(db).still_held(claim.message_id, token=claim.token)
    if not held:
        # Another worker closed this e-mail: nothing is sent in its name.
        logger.warning("lia_mailbox_claim_lost", user_id=str(user_id), run_id=run_id)
        return _GIVEN_BACK
    try:
        sent = await send_to_owner(
            user_id,
            kind=SentKind.QUESTION if asked is not None else SentKind.ANSWER,
            subject=thread.subject,
            markdown=body,
            footer=footer,
            answering=thread.answering,
            run_id=run_id,
            attachments=made.attached,
        )
    # It may have left: its e-mail failed, and nothing is written after it.
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "lia_mailbox_answer_send_failed",
            user_id=str(user_id),
            run_id=run_id,
            error_type=type(exc).__name__,
        )
        return _End(ReceivedStatus.FAILED, REASON_ANSWER_UNSENT, run_id=run_id)
    if isinstance(sent, SendRefusal):
        return _End(ReceivedStatus.FAILED, REASON_ANSWER_UNSENT, run_id=run_id)
    status = ReceivedStatus.ASKED if asked is not None else ReceivedStatus.ANSWERED
    return _End(status, run_id=run_id)


async def _ended(claim: _Claim, read: _Read) -> _End:
    """Run the turn and say how its e-mail ends."""
    ran = await _turn(claim, read)
    match ran.result.outcome:
        case RunOutcome.BUSY:
            return _GIVEN_BACK
        case RunOutcome.PENDING_QUESTION:
            return _End(ReceivedStatus.REFUSED, REASON_QUESTION_WAITING, "notice_question_waiting")
        case RunOutcome.QUOTA_BLOCKED:
            return _End(ReceivedStatus.REFUSED, REASON_QUOTA, "notice_quota", run_id=ran.run_id)
        case RunOutcome.FAILED:
            return _failed(ran.result, ran.run_id)
    end = await _reply(claim, read.thread, ran)
    if ran.resumed and end.status is not None and claim.answered is not None:
        # The turn ran on their answer: the question it had asked is answered.
        return replace(end, settles=claim.answered.sent_id)
    return end


async def _conclude(claim: _Claim, read: _Read) -> _End:
    """How the e-mail ends after its turn, with the thread its notice goes in."""
    return replace(await _ended(claim, read), thread=read.thread)


async def _close(claim: _Claim, end: _End) -> None:
    """Write what became of the e-mail; then, the row written, say it and archive it.

    The row first, with the question it settles, in one transaction: it is the fact every
    later pass reads. What follows it is best effort and cannot unsettle it, and happens
    only when THIS claim wrote the row — whoever closed it instead told the person.
    """
    user_id = claim.mailbox.user_id
    now = _now()
    async with get_db_context() as db:
        messages = LiaMailboxMessageRepository(db)
        if end.status is None:
            written = await messages.release(claim.message_id, token=claim.token, now=now)
        else:
            written = await messages.settle(
                claim.message_id,
                token=claim.token,
                status=end.status,
                now=now,
                reason=end.reason,
                run_id=end.run_id,
            )
            if written and end.settles is not None:
                await LiaMailboxSentRepository(db).settle_question(end.settles, now=now)
    if not written:
        logger.warning("lia_mailbox_claim_lost", user_id=str(user_id), run_id=end.run_id)
        return
    if end.status is None:
        # Given back: it stays in the inbox, and nothing is said of it yet.
        return
    _count_settled(claim, end, end.status, now)
    if end.notice is not None and end.thread is not None:
        await _attempted(
            _notify(user_id, end.thread, end.notice, claim.context.language, end.params),
            event="lia_mailbox_notice_failed",
            user_id=user_id,
        )
    # A discarded e-mail goes to the trash with the sweep.
    if end.status is not ReceivedStatus.DISCARDED:
        await _attempted(
            _leave_inbox(user_id, claim.gmail_message_id),
            event="lia_mailbox_archive_failed",
            user_id=user_id,
        )


def _count_settled(claim: _Claim, end: _End, status: ReceivedStatus, now: datetime) -> None:
    """Count an e-mail this claim closed; a reply that left is timed from its arrival.

    Counted only by the claim that wrote the row: an e-mail another worker closed is
    counted there. The two instants are subtracted as instants, and a mailbox's clock
    ahead of this one is no negative wait.
    """
    lia_mailbox_settled_total.labels(
        status=status.value, reason=end.counted_as or end.reason or REASON_NONE
    ).inc()
    if status in _REPLIED:
        lia_mailbox_answer_delay_seconds.observe(
            max(0.0, now.timestamp() - claim.received_at.timestamp())
        )


async def _attempted(step: Awaitable[None], *, event: str, user_id: UUID) -> None:
    """Run a step that follows a settled row: its failure is logged, never raised."""
    try:
        await step
    # The row is settled: what follows it never turns the pass into a failure.
    except Exception as exc:  # noqa: BLE001
        logger.exception(event, user_id=str(user_id), error_type=type(exc).__name__)


async def _notify(
    user_id: UUID, thread: _Thread, key: str, language: str, params: Mapping[str, object]
) -> None:
    """Tell the person something in the thread of their e-mail; a refusal is logged."""
    sent = await send_to_owner(
        user_id,
        kind=SentKind.NOTICE,
        subject=thread.subject,
        markdown=lia_mailbox_sentence(key, language, **params),
        answering=thread.answering,
    )
    if isinstance(sent, SendRefusal):
        logger.warning(
            "lia_mailbox_notice_unsent", user_id=str(user_id), notice=key, refusal=sent.value
        )


async def _leave_inbox(user_id: UUID, gmail_message_id: str) -> None:
    """Mark a settled e-mail read and take it off the inbox; it stays in the mailbox."""
    async with open_client_by_type(ConnectorType.GOOGLE_LIA_MAILBOX, user_id) as opened:
        if isinstance(opened, ClientUnavailable):
            return
        try:
            await opened.client.modify_message_labels(
                gmail_message_id, remove_label_ids=list(_SETTLED_LEAVES)
            )
        except (AuthenticationError, *_REFUSED) as exc:
            # The row is settled: an e-mail left in the inbox is known, never read again.
            logger.warning(
                "lia_mailbox_archive_failed", user_id=str(user_id), error_type=type(exc).__name__
            )


# --- the step ---------------------------------------------------------------------------


async def answer_one(user_id: UUID) -> ReceivedStatus | None:
    """Answer the account's oldest waiting e-mail, if it has one and may be answered now.

    Args:
        user_id: The account.

    Returns:
        What became of the e-mail; ``pending`` when it was given back to wait; None when
        nothing was claimed.
    """
    now = _now()
    claim = await _claim(user_id, now)
    if isinstance(claim, _Capped):
        if claim.waiting is not None:
            await _tell_waiting(user_id, claim.waiting, now)
        return None
    if claim is None:
        return None
    thread: _Thread | None = None
    try:
        read = await _read(claim, now)
        if isinstance(read, _Read):
            thread = read.thread
            end = await _conclude(claim, read)
        else:
            end = read
    # A defect never leaves a claim running under a live boot: its row says it failed.
    # Nothing had left by then (a send that breaks is its own end): the person is told.
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "lia_mailbox_answer_failed", user_id=str(user_id), error_type=type(exc).__name__
        )
        end = _End(ReceivedStatus.FAILED, REASON_DEFECT, "notice_failed", thread=thread)
    await _close(claim, end)
    return end.status or ReceivedStatus.PENDING


# --- telling the person about an e-mail no turn answered ----------------------------------


async def _tell_about(
    user_id: UUID, gmail_message_id: str, key: str, now: datetime, **params: object
) -> None:
    """Tell an account something in the thread of one of its e-mails, read for its headers."""
    async with get_db_context() as db:
        context = await resolve_run_context(db, user_id)
    if context is None:
        return
    async with open_client_by_type(ConnectorType.GOOGLE_LIA_MAILBOX, user_id) as opened:
        if isinstance(opened, ClientUnavailable):
            return
        try:
            arrival = await read_arrival(opened.client, gmail_message_id, now=now)
        except (AuthenticationError, *_REFUSED) as exc:
            logger.warning(
                "lia_mailbox_notice_unsent",
                user_id=str(user_id),
                notice=key,
                error_type=type(exc).__name__,
            )
            return
    if arrival is not None:
        await _notify(user_id, _thread_of(arrival), key, context.language, params)


async def _tell_waiting(user_id: UUID, gmail_message_id: str, now: datetime) -> None:
    """Tell the person, once, that their e-mails wait for the hour's ceiling."""
    await _tell_about(
        user_id,
        gmail_message_id,
        "notice_hourly_cap",
        now,
        count=settings.lia_mailbox_turns_per_hour,
    )


async def _tell_interrupted(turn: ClosedTurn, now: datetime) -> None:
    """Tell a person the turn of one of their e-mails was interrupted, and archive it."""
    await _tell_about(turn.user_id, turn.gmail_message_id, "notice_interrupted", now)
    await _leave_inbox(turn.user_id, turn.gmail_message_id)


async def tell_interrupted() -> int:
    """Close the turns dead workers left, and tell each person theirs was interrupted.

    Returns:
        How many turns were closed.
    """
    closed = await release_dead_turns()
    now = _now()
    for turn in closed:
        # Counted from the ledger's own answer, before anything is said: a notice that
        # fails loses no count.
        lia_mailbox_settled_total.labels(
            status=ReceivedStatus.FAILED.value, reason=REASON_INTERRUPTED
        ).inc()
        try:
            await _tell_interrupted(turn, now)
        except Exception as exc:  # noqa: BLE001 - one notice never stops the others
            logger.exception(
                "lia_mailbox_interrupted_notice_failed",
                user_id=str(turn.user_id),
                error_type=type(exc).__name__,
            )
    return len(closed)

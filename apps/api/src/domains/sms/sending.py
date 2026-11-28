"""The one door that sends an SMS: claim the submission, hand each recipient's e-mail over.

Spec 2026-11-18, § 5.4. Every caller — the page, the settings test, a retry, the assistant's
confirmed card — comes through here: nothing else writes an ``out`` row, and only this door
drives the transport (``sending_transport``).

1. A replayed submission key answers what became of it, before any mailbox is opened.
2. The mailbox is opened ONCE: it sends every recipient's e-mail, to the address the iPhone
   receives (its own, or one the person proved theirs), and the claim checks that pair
   against what the person last confirmed.
3. The whole submission is CLAIMED in one short transaction under the owner lock: switches,
   activation, the confirmed route, the answered SMS, the day's and the minute's caps and the
   archive's byte budget for ALL its recipients together; then one ``out`` row per recipient in
   ``queued``. A group message is never half refused by a cap or a budget.
4. Each recipient, in order (owner: one e-mail each): the attempt is marked ``sending`` and
   committed BEFORE the hand-off (ADR-263); the e-mail is handed over once with no session
   open (ADR-304); the outcome is settled from the explicit result, conditioned on the
   attempt's token. A lost answer is ``unknown`` and is never sent again (ADR-221). The
   recipients run as a task the request owns to its end: a dropped connection does not stop
   the ones left, and the page reads their states when it comes back.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, NoReturn
from uuid import UUID, uuid4, uuid5

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import SMS_DISPLAY_INDEX_VERSION
from src.core.exceptions import (
    AuthorizationError,
    ResourceConflictError,
    ResourceNotFoundError,
    raise_structured_validation_error,
)
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.connectors.act_refusals import OUTCOME_UNKNOWN
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.ingestion.authority import lock_active_owner
from src.domains.ingestion.key_material import key_for_owner
from src.domains.sms.content import read_sms_content
from src.domains.sms.index_projection import prepare_index_projection
from src.domains.sms.models import SmsMessage, SmsSearchTerm
from src.domains.sms.relation_invalidation import forget_sms_debriefs
from src.domains.sms.search import blind_digest
from src.domains.sms.sender_policy import normalize_sender
from src.domains.sms.sending_models import SmsOutgoing
from src.domains.sms.sending_schemas import (
    SmsAuthor,
    SmsRecipientOutcome,
    SmsSendRequest,
    SmsSendResult,
    displayed_state,
    read_author,
    read_state,
)
from src.domains.sms.sending_settings import chosen_destination, destination_digest, sending_row
from src.domains.sms.sending_transport import (
    HandOff,
    Mailbox,
    hand_off,
    open_mailbox,
    require_ready,
)
from src.domains.sms.sensitive_filter import contains_access_secret
from src.domains.telephony.phone_numbers import (
    deployment_region,
    mobile_line,
    read_line,
    reply_line,
)
from src.infrastructure.async_utils import finish_owned_task, write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_sms_sending import sms_send_outcomes_total

#: Re-deliveries of a cancellation the settling write survives.
_SETTLE_ATTEMPTS: Final = 3


@dataclass(frozen=True, slots=True)
class _Claimed:
    """One recipient's claimed row."""

    message_id: UUID
    line: str


@dataclass(frozen=True, slots=True)
class _Route:
    """What every e-mail of a hand-off carries and where it goes: the code, the destination."""

    code: str
    destination: str


@dataclass(frozen=True, slots=True)
class _Authority:
    """What the owner lock established: the owner's key, the code, where the commands go."""

    key: bytes
    code: str
    destination: str


@dataclass(frozen=True, slots=True)
class _Claim:
    """A claimed submission: its rows, in the recipients' order, and where their e-mails go."""

    submission_id: UUID
    rows: tuple[_Claimed, ...]
    code: str
    destination: str


@dataclass(frozen=True, slots=True)
class _Reclaimed:
    """A retry's claim: the row handed over again, with what its e-mail carries and where."""

    row: _Claimed
    text: str
    code: str
    destination: str
    author: SmsAuthor


def recipient_lines(request: SmsSendRequest) -> tuple[str, ...]:
    """Every recipient's E.164 line, or the submission is refused naming the refused one.

    An answer goes to a line that texted (``reply_line``); a new SMS to a mobile line
    (``mobile_line``): the number decides, never a contact's label (owner).

    Raises:
        StructuredValidationError: ``sms_recipient_refused`` (with the recipient's place and
            what its number reads as) or ``sms_recipient_duplicate``.
    """
    rule = reply_line if request.in_reply_to is not None else mobile_line
    lines: list[str] = []
    for index, typed in enumerate(request.recipients):
        line = rule(typed)
        if line is None:
            _refuse_recipient(index, typed)
        lines.append(line)
    if len(set(lines)) != len(lines):
        raise_structured_validation_error(
            "sms_recipient_duplicate",
            ["body", "recipients"],
            "The same number is listed twice.",
            None,
            {},
        )
    return tuple(lines)


def require_sendable_text(text: str) -> None:
    """Refuse a text carrying an access secret (a code, a password, a sign-in link).

    The archive keeps no access secret, received or sent (ADR-357's filter): a sent SMS is
    archived, so one that holds a secret is sent from the phone instead, never through LIA.

    Raises:
        StructuredValidationError: ``sms_text_sensitive``.
    """
    if contains_access_secret(text):
        raise_structured_validation_error(
            "sms_text_sensitive",
            ["body", "body"],
            "This text looks like a code or a password: send it from your phone.",
            None,
            {},
        )


async def send_sms(owner: UUID, request: SmsSendRequest, *, author: SmsAuthor) -> SmsSendResult:
    """Send one submission: claimed whole, handed over recipient by recipient.

    Args:
        owner: The account sending.
        request: The recipients, the text, the answered SMS, the submission's key.
        author: The person's own hand, or the assistant's confirmed card.

    Returns:
        Each recipient's outcome, in order; a replayed key returns the stored outcomes.

    Raises:
        StructuredValidationError: A recipient or the text is refused.
        ResourceNotFoundError: The answered SMS is not one of the owner's received SMS.
        ResourceConflictError: No usable mail connector, a changed destination, a cap, the
            archive's budget, or a submission key reused for another submission.
        AuthorizationError: Sending is switched off or not activated.
    """
    lines = recipient_lines(request)
    require_sendable_text(request.body)
    keys = _recipient_keys(request, lines)
    async with get_db_context() as db:
        replayed = await _replayed(db, owner, request, keys)
    if replayed is not None:
        return replayed
    async with open_mailbox(owner) as mailbox:
        sender = require_ready(mailbox)
        claim = await _claim(owner, request, lines, keys, author, sender)
        if isinstance(claim, SmsSendResult):
            return claim
        work = asyncio.create_task(_hand_over_all(owner, claim, request.body, mailbox, author))
        outcomes = await finish_owned_task(work)
    return SmsSendResult(submission_id=claim.submission_id, outcomes=outcomes)


async def retry_sms(owner: UUID, message_id: UUID) -> SmsRecipientOutcome:
    """Hand a sent SMS over again, when it certainly never left.

    Only a ``failed`` hand-off, or a claim nobody attempted within its bound, may be retried;
    an ``unknown`` one may have left and is never sent twice (« send again anyway » is a NEW
    submission the person makes).

    Raises:
        ResourceNotFoundError: Not one of the owner's sent SMS.
        ResourceConflictError: The hand-off may have left, is under way, or is done; no usable
            mail connector, or a changed destination.
        AuthorizationError: Sending is switched off or not activated.
    """
    async with open_mailbox(owner) as mailbox:
        sender = require_ready(mailbox)
        reclaimed = await _reclaim(owner, message_id, sender)
        work = asyncio.create_task(
            _hand_over(
                owner,
                reclaimed.row,
                reclaimed.text,
                mailbox,
                _Route(reclaimed.code, reclaimed.destination),
                reclaimed.author,
            )
        )
        return await finish_owned_task(work)


def _refuse_recipient(index: int, typed: str) -> NoReturn:
    """Refuse a recipient, saying what its number reads as (never the number itself)."""
    raise_structured_validation_error(
        "sms_recipient_refused",
        ["body", "recipients", str(index)],
        "This number cannot receive an SMS from LIA.",
        None,
        {"index": index, "kind": read_line(typed).kind, "region": deployment_region()},
    )


def _recipient_keys(request: SmsSendRequest, lines: Sequence[str]) -> tuple[UUID, ...]:
    """One key per recipient, derived from the submission's: a replay maps to the same rows."""
    return tuple(uuid5(request.idempotency_key, line) for line in lines)


async def _authorised(db: AsyncSession, owner: UUID, sender: str) -> _Authority:
    """Under the owner lock: switches on, sending activated, the confirmed route still true.

    Args:
        db: The claim's session.
        owner: Whose sending.
        sender: The address the open mailbox states.

    Returns:
        The owner's key, the sending code, and where the commands go.

    Raises:
        AuthorizationError: Sending is switched off or not activated.
        ResourceConflictError: The sender or the destination changed since the person last
            confirmed their Shortcut (``DESTINATION_CHANGED``).
    """
    user = await lock_active_owner(db, owner)
    await require_capability_fresh(db, PlatformCapability.SMS)
    await require_capability_fresh(db, PlatformCapability.SMS_SENDING)
    row = await sending_row(db, owner)
    if row is None or not row.enabled or not row.code_encrypted:
        raise AuthorizationError(detail={"error_code": "SMS_SENDING_DISABLED"})
    destination = chosen_destination(row) or sender
    if row.destination_digest != destination_digest(user, sender, destination):
        raise ResourceConflictError("sms_sending", detail={"error_code": "DESTINATION_CHANGED"})
    return _Authority(key_for_owner(user), decrypt_data(row.code_encrypted), destination)


async def _claim(
    owner: UUID,
    request: SmsSendRequest,
    lines: Sequence[str],
    keys: Sequence[UUID],
    author: SmsAuthor,
    sender: str,
) -> _Claim | SmsSendResult:
    """Claim the whole submission in one transaction, or answer the one already claimed."""
    async with get_db_context() as db:
        authority = await _authorised(db, owner, sender)
        key = authority.key
        replayed = await _replayed(db, owner, request, keys)
        if replayed is not None:
            return replayed
        if request.in_reply_to is not None:
            await _require_answerable(db, owner, request.in_reply_to, lines[0])
        await _require_room(db, owner, len(lines))
        projections = [
            await prepare_index_projection(owner, line, request.body, key=key) for line in lines
        ]
        await _require_budget(db, owner, sum(item.logical_bytes for item in projections))
        # The request key names the complete act, not just its current recipients.
        submission = request.idempotency_key
        now = datetime.now(UTC)
        rows: list[_Claimed] = []
        for line, idempotency, projection in zip(lines, keys, projections, strict=True):
            message = SmsMessage(
                id=uuid4(),
                user_id=owner,
                direction="out",
                receipt_id=None,
                sender_encrypted=encrypt_data(line),
                sender_hash=blind_digest(owner, "sender", normalize_sender(line), key=key),
                body_encrypted=encrypt_data(request.body),
                origin="lia",
                received_at=now,
                date_kind="captured",
                logical_bytes=projection.logical_bytes,
                search_complete=projection.complete,
            )
            db.add(message)
            await db.flush()
            db.add(
                SmsSearchTerm(
                    user_id=owner,
                    message_id=message.id,
                    term_hashes=list(projection.terms),
                    display_hashes=list(projection.display_terms),
                    display_version=SMS_DISPLAY_INDEX_VERSION,
                    display_complete=projection.display_complete,
                )
            )
            db.add(
                SmsOutgoing(
                    user_id=owner,
                    message_id=message.id,
                    submission_id=submission,
                    idempotency_key=idempotency,
                    author=author,
                    state="queued",
                    in_reply_to_id=request.in_reply_to,
                )
            )
            rows.append(_Claimed(message.id, line))
        await db.flush()
        await forget_sms_debriefs(db, owner)
    return _Claim(submission, tuple(rows), authority.code, authority.destination)


async def _replayed(
    db: AsyncSession, owner: UUID, request: SmsSendRequest, keys: Sequence[UUID]
) -> SmsSendResult | None:
    """What became of a submission already claimed under these keys, in the recipients' order.

    Raises:
        ResourceConflictError: ``SMS_SUBMISSION_REUSED`` — the key was used for other
            recipients or another text (a client defect: nothing is sent, nothing guessed).
    """
    groups = select(SmsOutgoing.submission_id).where(
        SmsOutgoing.user_id == owner,
        or_(
            SmsOutgoing.submission_id == request.idempotency_key,
            SmsOutgoing.idempotency_key.in_(keys),
        ),
    )
    found = (
        await db.execute(
            select(SmsOutgoing, SmsMessage.sender_encrypted, SmsMessage.body_encrypted)
            .join(SmsMessage, SmsMessage.id == SmsOutgoing.message_id)
            .where(SmsOutgoing.user_id == owner, SmsOutgoing.submission_id.in_(groups))
        )
    ).all()
    if not found:
        return None
    by_key = {row.idempotency_key: (row, sender, body) for row, sender, body in found}
    if (
        len({row.submission_id for row, _, _ in found}) != 1
        or set(by_key) != set(keys)
        or any(read_sms_content(body) != request.body for _, _, body in by_key.values())
    ):
        raise ResourceConflictError("sms_sending", detail={"error_code": "SMS_SUBMISSION_REUSED"})
    now = datetime.now(UTC)
    outcomes = []
    for key in keys:
        row, sender, _ = by_key[key]
        outcomes.append(
            SmsRecipientOutcome(
                message_id=row.message_id,
                line=read_sms_content(sender),
                state=displayed_state(read_state(row.state), row.updated_at, now),
                error_code=row.error_code,
            )
        )
    return SmsSendResult(submission_id=found[0][0].submission_id, outcomes=outcomes)


async def _require_answerable(db: AsyncSession, owner: UUID, message_id: UUID, line: str) -> None:
    """An answer answers one of the owner's RECEIVED SMS, on the line that texted.

    A sender that reads as a line is answered on that line and no other; a sender that is a
    name (no line of its own) is answered on a mobile line the person chose.

    Raises:
        ResourceNotFoundError: Not one of the owner's received SMS.
        StructuredValidationError: ``sms_reply_line_mismatch``, or a non-mobile line for a
            name.
    """
    sender = await db.scalar(
        select(SmsMessage.sender_encrypted).where(
            SmsMessage.user_id == owner,
            SmsMessage.id == message_id,
            SmsMessage.direction == "in",
        )
    )
    if sender is None:
        raise ResourceNotFoundError("sms", message_id)
    texted = reply_line(read_sms_content(sender))
    if texted is None:
        if mobile_line(line) is None:
            _refuse_recipient(0, line)
        return
    if texted != line:
        raise_structured_validation_error(
            "sms_reply_line_mismatch",
            ["body", "recipients", "0"],
            "An answer goes to the number that sent the SMS.",
            None,
            {},
        )


async def _require_room(db: AsyncSession, owner: UUID, count: int) -> None:
    """The day's and the minute's caps, for the whole submission at once."""
    now = datetime.now(UTC)
    day, minute = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(SmsOutgoing.created_at >= now - timedelta(minutes=1)),
            ).where(
                SmsOutgoing.user_id == owner,
                SmsOutgoing.created_at >= now - timedelta(days=1),
            )
        )
    ).one()
    if day + count > settings.sms_send_max_per_day:
        raise ResourceConflictError(
            "sms_sending",
            detail={"error_code": "SMS_SEND_DAY_CAP", "cap": settings.sms_send_max_per_day},
        )
    if minute + count > settings.sms_send_max_per_minute:
        raise ResourceConflictError(
            "sms_sending",
            detail={"error_code": "SMS_SEND_MINUTE_CAP", "cap": settings.sms_send_max_per_minute},
        )


async def _require_budget(db: AsyncSession, owner: UUID, added: int) -> None:
    """The archive's logical bytes: a send never makes received SMS ``storage_full``."""
    occupied = (
        await db.scalar(
            select(func.coalesce(func.sum(SmsMessage.logical_bytes), 0)).where(
                SmsMessage.user_id == owner
            )
        )
        or 0
    )
    if occupied + added > settings.sms_archive_max_logical_bytes:
        raise ResourceConflictError("sms_sending", detail={"error_code": "STORAGE_FULL"})


async def _reclaim(owner: UUID, message_id: UUID, sender: str) -> _Reclaimed:
    """Claim a retry: a hand-off certainly not made goes back to ``queued``."""
    async with get_db_context() as db:
        authority = await _authorised(db, owner, sender)
        found = (
            await db.execute(
                select(SmsOutgoing, SmsMessage.sender_encrypted, SmsMessage.body_encrypted)
                .join(SmsMessage, SmsMessage.id == SmsOutgoing.message_id)
                .where(SmsOutgoing.user_id == owner, SmsOutgoing.message_id == message_id)
                .with_for_update(of=SmsOutgoing)
            )
        ).one_or_none()
        if found is None:
            raise ResourceNotFoundError("sms", message_id)
        outgoing, line_encrypted, body = found
        shown = displayed_state(read_state(outgoing.state), outgoing.updated_at, datetime.now(UTC))
        if shown != "failed":
            raise ResourceConflictError(
                "sms_sending", detail={"error_code": "SMS_NOT_RETRYABLE", "state": shown}
            )
        outgoing.state = "queued"
        outgoing.attempt_token = None
        outgoing.error_code = None
        outgoing.settled_at = None
        return _Reclaimed(
            _Claimed(message_id, read_sms_content(line_encrypted)),
            read_sms_content(body),
            authority.code,
            authority.destination,
            read_author(outgoing.author),
        )


async def _hand_over_all(
    owner: UUID, claim: _Claim, text: str, mailbox: Mailbox, author: SmsAuthor
) -> list[SmsRecipientOutcome]:
    """Every claimed recipient, in order: one e-mail each."""
    route = _Route(claim.code, claim.destination)
    return [await _hand_over(owner, row, text, mailbox, route, author) for row in claim.rows]


async def _hand_over(
    owner: UUID, row: _Claimed, text: str, mailbox: Mailbox, route: _Route, author: SmsAuthor
) -> SmsRecipientOutcome:
    """One recipient: marked, handed to the mail provider once, settled from what it answered."""
    token = await _mark(owner, row.message_id)
    if token is None:
        # Another hand-off holds this row, or settled it: nothing is sent twice, and where it
        # stands is read, never guessed.
        return await _standing(owner, row)
    cancelled = False
    try:
        result = await hand_off(mailbox, route.destination, row.line, text, route.code)
    except asyncio.CancelledError:
        # Cancelled once the e-mail may have left: its outcome is unknown, and settled so.
        result, cancelled = HandOff("unknown", OUTCOME_UNKNOWN), True
    interrupted = await write_through_cancellation(
        lambda: _settle(owner, row.message_id, token, result),
        attempts=_SETTLE_ATTEMPTS,
        label="sms_send_settle",
    )
    sms_send_outcomes_total.labels(author=author, outcome=result.state).inc()
    if cancelled or interrupted:
        raise asyncio.CancelledError
    return SmsRecipientOutcome(
        message_id=row.message_id, line=row.line, state=result.state, error_code=result.error_code
    )


async def _standing(owner: UUID, row: _Claimed) -> SmsRecipientOutcome:
    """Where a claimed row's hand-off stands now, as the person reads it."""
    async with get_db_context() as db:
        outgoing = await db.scalar(
            select(SmsOutgoing).where(
                SmsOutgoing.user_id == owner, SmsOutgoing.message_id == row.message_id
            )
        )
    if outgoing is None:
        raise ResourceNotFoundError("sms", row.message_id)
    return SmsRecipientOutcome(
        message_id=row.message_id,
        line=row.line,
        state=displayed_state(read_state(outgoing.state), outgoing.updated_at, datetime.now(UTC)),
        error_code=outgoing.error_code,
    )


async def _mark(owner: UUID, message_id: UUID) -> UUID | None:
    """``queued → sending`` under a fresh attempt token, committed before the hand-off."""
    token = uuid4()
    async with get_db_context() as db:
        marked = await db.scalar(
            update(SmsOutgoing)
            .where(
                SmsOutgoing.user_id == owner,
                SmsOutgoing.message_id == message_id,
                SmsOutgoing.state == "queued",
            )
            .values(state="sending", attempts=SmsOutgoing.attempts + 1, attempt_token=token)
            .returning(SmsOutgoing.id)
        )
    return token if marked is not None else None


async def _settle(owner: UUID, message_id: UUID, token: UUID, result: HandOff) -> None:
    """Close the attempt from its explicit outcome, only if it is still this attempt's."""
    async with get_db_context() as db:
        await db.execute(
            update(SmsOutgoing)
            .where(
                SmsOutgoing.user_id == owner,
                SmsOutgoing.message_id == message_id,
                SmsOutgoing.attempt_token == token,
                SmsOutgoing.state == "sending",
            )
            .values(state=result.state, error_code=result.error_code, settled_at=datetime.now(UTC))
        )

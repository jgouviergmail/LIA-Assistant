"""The ONE door an e-mail leaves LIA's own mailbox through (spec 2026-12-23, §8).

**It takes no recipient.** It is given an account and reads that account's VERIFIED address
at every send — the only address LIA ever writes to from this mailbox. No caller can name
another: nothing here accepts one, the mailbox's client offers no other sender
(``GoogleLiaMailboxClient``), and a structural test refuses any other caller of the client's
one way out.

A send is an effect (ADR-263), so it is claimed before it happens and closed from an
explicit result:

1. one short transaction reads who is written to and writes the row — refused before
   anything else when the capability is off, no mailbox is connected, the account has no
   verified address, that address is the mailbox's own, or the account reached its daily
   ceiling (counted under a lock, so two senders never both take the last place);
2. no session is open while the provider is asked (ADR-304), and the message leaves ONCE:
   a send whose answer is lost is ``unknown`` — it may have left — and is never sent again;
3. the row is closed whatever happens, a cancellation included.

Whether Gmail keeps the ``Message-ID`` a caller supplies was not measured: the message is
read back once sent, and the row keeps the identifier the mailbox really gave it — the one
a reply will name.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from functools import partial
from typing import Final
from uuid import UUID, uuid4

import structlog
from sqlalchemy import select

from src.core.config import settings
from src.core.constants import ASSISTANT_NAME, GMAIL_FORMAT_METADATA
from src.core.exceptions import AuthenticationError, ConnectorAPIError, ExternalServiceError
from src.core.field_names import FIELD_OAUTH_ACCOUNT_EMAIL
from src.domains.connectors.active_client import ClientUnavailable, open_client_by_type
from src.domains.connectors.clients.google_lia_mailbox_client import (
    AnsweredMessage,
    GoogleLiaMailboxClient,
    OwnerMail,
)
from src.domains.connectors.lia_mailbox_anchor import hold_connection
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.lia_mailbox.capability import mailbox_offered
from src.domains.lia_mailbox.models import SentKind, SentStatus
from src.domains.lia_mailbox.repository import LiaMailboxSentRepository
from src.domains.users.verified_address import verified_address_of
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.email.mailbox_identity import (
    canonical_domain,
    fold_ascii_case,
    is_plain_address,
    same_mailbox,
)
from src.infrastructure.email.markdown_email import email_bodies
from src.infrastructure.email.outgoing import OutgoingAttachment
from src.infrastructure.observability.metrics_lia_mailbox import (
    RESULT_SENT,
    lia_mailbox_sent_total,
)

__all__ = ["SendRefusal", "SentMail", "send_to_owner"]

logger = structlog.get_logger(__name__)

#: The window the daily ceiling counts over.
_DAY: Final = timedelta(hours=24)
#: Re-deliveries of a stop survived while the row of a send is closed.
_CLOSE_GRACE_ATTEMPTS: Final = 3
#: Why a send's row is not ``sent``: codes kept with the row.
_REASON_NO_MAILBOX: Final = "no_mailbox"
_REASON_REFUSED: Final = "refused"
_REASON_ANSWER_LOST: Final = "answer_lost"
_REASON_INTERRUPTED: Final = "interrupted"


class SendRefusal(StrEnum):
    """Why an e-mail did not leave."""

    SWITCHED_OFF = "switched_off"
    """The capability is off, for the deployment or by the operator."""
    NOT_CONNECTED = "not_connected"
    """The account has no active mailbox for LIA, or its token was refused."""
    OWNER_ADDRESS_UNVERIFIED = "owner_address_unverified"
    """The account has no verified address that is one plain address."""
    SAME_ADDRESS = "same_address"
    """The account's address is the mailbox's own: LIA would write to itself."""
    DAILY_CAP = "daily_cap"
    """The account reached the most e-mails LIA may send it in a day."""
    PROVIDER = "provider"
    """The provider refused the message: nothing left."""
    UNKNOWN = "unknown"
    """The provider's answer was lost: the e-mail may have left, and is never sent again —
    by this door or, for a caller that has one, by another way."""


@dataclass(frozen=True, slots=True)
class SentMail:
    """An e-mail that left.

    Attributes:
        sent_id: Its row in the ledger.
        gmail_message_id: The provider's id of the message.
        gmail_thread_id: The provider's id of its thread.
        rfc_message_id: The ``Message-ID`` it carries in the mailbox: what a reply names.
    """

    sent_id: UUID
    gmail_message_id: str
    gmail_thread_id: str
    rfc_message_id: str


@dataclass(frozen=True, slots=True)
class _Claimed:
    """What the claim read and wrote: who is written to, from where, under which row."""

    sent_id: UUID
    owner_address: str
    mailbox_address: str
    message_id: str


@dataclass(frozen=True, slots=True)
class _Delivery:
    """What became of a claimed send, as its row is closed."""

    status: SentStatus
    reason: str | None = None
    gmail_message_id: str | None = None
    gmail_thread_id: str | None = None
    rfc_message_id: str | None = None


def _now() -> datetime:
    """The door's clock (one seam, so a test pins the instant)."""
    return datetime.now(UTC)


def _new_message_id(mailbox_address: str) -> str:
    """A ``Message-ID`` of the mailbox's own domain, for an e-mail about to leave."""
    domain = canonical_domain(mailbox_address.rpartition("@")[2]) or "localhost"
    return f"<{uuid4().hex}.lia@{domain}>"


async def _claim(
    user_id: UUID, *, kind: SentKind, run_id: str | None, now: datetime
) -> _Claimed | SendRefusal:
    """Read who is written to and write the send's row, in one short transaction.

    The connection is held from its reading to the row's commit: a send's row belongs to
    it, so one claimed while an unlink removes the mailbox waits for the unlink's answer
    and is written nothing behind it.
    """
    async with get_db_context() as db:
        connector: Connector | None = await db.scalar(
            select(Connector).where(
                Connector.user_id == user_id,
                Connector.connector_type == ConnectorType.GOOGLE_LIA_MAILBOX,
                Connector.status == ConnectorStatus.ACTIVE,
            )
        )
        if connector is None or not await hold_connection(db, user_id, connector.id):
            return SendRefusal.NOT_CONNECTED
        owner_address = await verified_address_of(db, user_id)
        if owner_address is None or not is_plain_address(owner_address):
            return SendRefusal.OWNER_ADDRESS_UNVERIFIED
        stored = (connector.connector_metadata or {}).get(FIELD_OAUTH_ACCOUNT_EMAIL)
        mailbox_address = stored if isinstance(stored, str) else ""
        if not is_plain_address(mailbox_address):
            return SendRefusal.NOT_CONNECTED
        if same_mailbox(owner_address, mailbox_address):
            return SendRefusal.SAME_ADDRESS
        message_id = _new_message_id(mailbox_address)
        sent_id = await LiaMailboxSentRepository(db).claim_within(
            user_id,
            kind=kind,
            rfc_message_id=message_id,
            now=now,
            since=now - _DAY,
            ceiling=settings.lia_mailbox_sent_per_day,
            run_id=run_id,
        )
    if sent_id is None:
        return SendRefusal.DAILY_CAP
    return _Claimed(sent_id, owner_address, mailbox_address, message_id)


async def _message_id_kept(client: GoogleLiaMailboxClient, gmail_message_id: str) -> str | None:
    """The ``Message-ID`` the mailbox gave a message it just sent; None when unread."""
    try:
        message = await client.get_message(
            gmail_message_id, format=GMAIL_FORMAT_METADATA, use_cache=False
        )
    except (AuthenticationError, ConnectorAPIError, ExternalServiceError) as exc:
        logger.warning("lia_mailbox_sent_id_unread", error_type=type(exc).__name__)
        return None
    for header in (message.get("payload") or {}).get("headers") or []:
        if fold_ascii_case(str(header.get("name", ""))) == "message-id":
            return " ".join(str(header.get("value", "")).split()) or None
    return None


async def _deliver(
    user_id: UUID, claimed: _Claimed, mail: OwnerMail, answering: AnsweredMessage | None
) -> _Delivery:
    """Hand the message to the mailbox, once, and say what came of it."""
    async with open_client_by_type(ConnectorType.GOOGLE_LIA_MAILBOX, user_id) as opened:
        if isinstance(opened, ClientUnavailable):
            return _Delivery(SentStatus.FAILED, _REASON_NO_MAILBOX)
        client = opened.client
        if not isinstance(client, GoogleLiaMailboxClient):
            return _Delivery(SentStatus.FAILED, _REASON_NO_MAILBOX)
        try:
            answer = await client.send_owner_mail(mail, answering=answering)
        except AuthenticationError:
            # The client marked its connector: it waits for its reconnection.
            return _Delivery(SentStatus.FAILED, _REASON_NO_MAILBOX)
        except ConnectorAPIError:
            return _Delivery(SentStatus.FAILED, _REASON_REFUSED)
        except ExternalServiceError:
            # It may have left: said unknown, and never sent again.
            return _Delivery(SentStatus.UNKNOWN, _REASON_ANSWER_LOST)
        gmail_message_id = str(answer.get("id") or "")
        kept = await _message_id_kept(client, gmail_message_id) if gmail_message_id else None
    return _Delivery(
        SentStatus.SENT,
        gmail_message_id=gmail_message_id or None,
        gmail_thread_id=str(answer.get("threadId") or "") or None,
        rfc_message_id=kept or claimed.message_id,
    )


async def _close(sent_id: UUID, delivery: _Delivery, claimed_id: str) -> None:
    """Close a send's row from what became of it, in a session of its own."""
    async with get_db_context() as db:
        await LiaMailboxSentRepository(db).settle(
            sent_id,
            status=delivery.status,
            now=_now(),
            gmail_message_id=delivery.gmail_message_id,
            gmail_thread_id=delivery.gmail_thread_id,
            rfc_message_id=(
                delivery.rfc_message_id if delivery.rfc_message_id != claimed_id else None
            ),
            reason=delivery.reason,
        )


_REFUSAL_OF: Final = {
    _REASON_NO_MAILBOX: SendRefusal.NOT_CONNECTED,
    _REASON_REFUSED: SendRefusal.PROVIDER,
    _REASON_ANSWER_LOST: SendRefusal.UNKNOWN,
    # A stop or a defect while the provider was asked: the request may have left.
    _REASON_INTERRUPTED: SendRefusal.UNKNOWN,
}


def _refusal_of(delivery: _Delivery) -> SendRefusal | None:
    """Why a send's e-mail did not leave, as the door says it; None when it left."""
    if delivery.status is SentStatus.SENT:
        return None
    return _REFUSAL_OF[delivery.reason or _REASON_REFUSED]


def _count(kind: SentKind, refusal: SendRefusal | None) -> None:
    """Count one send the door decided: an e-mail that left, or why none did."""
    lia_mailbox_sent_total.labels(
        kind=kind.value, result=refusal.value if refusal is not None else RESULT_SENT
    ).inc()


async def send_to_owner(
    user_id: UUID,
    *,
    kind: SentKind,
    subject: str,
    markdown: str,
    footer: str | None = None,
    answering: AnsweredMessage | None = None,
    run_id: str | None = None,
    attachments: Sequence[OutgoingAttachment] = (),
) -> SentMail | SendRefusal:
    """Send one e-mail from LIA's mailbox to the account's own verified address.

    Args:
        user_id: The account: its verified address is read here, at this send.
        kind: Why LIA writes (an answer, a question, a notification, a tool, a notice).
        subject: The subject, as it leaves.
        markdown: The body's words, as Markdown.
        footer: LIA's own closing sentence (a cost), as plain text; None for none.
        answering: The person's message it replies to, in whose thread it goes.
        run_id: The turn it belongs to, when it has one.
        attachments: The files it carries.

    Returns:
        The e-mail that left, or why none did.
    """
    if not await mailbox_offered():
        _count(kind, SendRefusal.SWITCHED_OFF)
        return SendRefusal.SWITCHED_OFF
    # Rendered BEFORE the claim, so nothing can end the send between its row and its
    # close; beside the loop, never on it: a parser's worst case is CPU.
    html_body, text_body = await asyncio.to_thread(email_bodies, markdown, footer=footer)
    claimed = await _claim(user_id, kind=kind, run_id=run_id, now=_now())
    if isinstance(claimed, SendRefusal):
        logger.info(
            "lia_mailbox_send_refused", user_id=str(user_id), kind=kind.value, refusal=claimed.value
        )
        _count(kind, claimed)
        return claimed
    mail = OwnerMail(
        to=claimed.owner_address,
        subject=subject,
        html_body=html_body,
        text_body=text_body,
        message_id=claimed.message_id,
        sender=f"{ASSISTANT_NAME} <{claimed.mailbox_address}>",
        attachments=attachments,
    )
    delivery = _Delivery(SentStatus.UNKNOWN, _REASON_INTERRUPTED)
    try:
        delivery = await _deliver(user_id, claimed, mail, answering)
    finally:
        # Counted from what the send came to — a stop or a defect included — before its
        # row is closed: nothing that follows can lose the count.
        refusal = _refusal_of(delivery)
        _count(kind, refusal)
        # Closed whatever ends the send — a stop included: the row never stays « claimed ».
        stopped = await write_through_cancellation(
            partial(_close, claimed.sent_id, delivery, claimed.message_id),
            attempts=_CLOSE_GRACE_ATTEMPTS,
            label="lia_mailbox_send_close",
        )
    if stopped:
        raise asyncio.CancelledError()
    if refusal is not None:
        logger.warning(
            "lia_mailbox_send_failed", user_id=str(user_id), kind=kind.value, reason=delivery.reason
        )
        return refusal
    return SentMail(
        sent_id=claimed.sent_id,
        gmail_message_id=delivery.gmail_message_id or "",
        gmail_thread_id=delivery.gmail_thread_id or "",
        rfc_message_id=delivery.rfc_message_id or claimed.message_id,
    )

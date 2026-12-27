"""The Gmail client of LIA's own mailbox.

The mailbox LIA is written to and writes from is a Gmail account like any other, so its
client IS the Gmail client. What differs is whose account it is, and that is carried by
the connector type: credentials are read and refreshed under it, the rate limit is keyed
by it, and the mail caches are partitioned by the grant behind it — none of which may
ever meet the person's own Gmail.

**What leaves it** differs too (spec 2026-12-23, §8). LIA writes from this mailbox to ONE
person, its owner, so the client offers ONE way out, :meth:`send_owner_mail`, which the
send door alone calls (``lia_mailbox/sending.py``, guarded) with the address it read. The
senders of a person's own mailbox — a new message, a reply, a forward, a draft sent — take
a recipient from whoever calls them: here they refuse, before anything is asked of the
provider. A message that leaves declares itself automatic, so no responder answers it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NoReturn

import structlog

from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.models import ConnectorType
from src.infrastructure.email.outgoing import (
    OutgoingAttachment,
    alternative_body,
    with_attachments,
)

logger = structlog.get_logger(__name__)

#: What a message LIA wrote says of itself (RFC 3834): no vacation responder answers it.
_AUTO_GENERATED = "auto-generated"
_AUTO_REPLIED = "auto-replied"


class OnlyToItsOwner(RuntimeError):
    """A sender of a person's own mailbox was called on LIA's: a programming error."""


def _refused(sender: str) -> NoReturn:
    raise OnlyToItsOwner(
        f"{sender} is not offered on LIA's own mailbox: it writes to its owner alone, "
        "through send_owner_mail"
    )


def _one_line(value: str) -> str:
    """A header's value on one line: nothing it holds can start another header."""
    return " ".join(value.split())


@dataclass(frozen=True, slots=True)
class OwnerMail:
    """One e-mail LIA sends its owner.

    Attributes:
        to: The owner's address, as the send door read it: one bare address.
        subject: The subject.
        html_body: The HTML body, safe to draw.
        text_body: The same words as plain text.
        message_id: The ``Message-ID`` it leaves under (the provider may give it another).
        sender: The ``From`` it shows, a name and the mailbox's own address; None for
            the mailbox's default.
        attachments: The files it carries.
    """

    to: str
    subject: str
    html_body: str
    text_body: str
    message_id: str
    sender: str | None = None
    attachments: Sequence[OutgoingAttachment] = ()


@dataclass(frozen=True, slots=True)
class AnsweredMessage:
    """The message an e-mail of LIA's answers, as its thread names it.

    Attributes:
        thread_id: The provider's id of the thread.
        message_id: The answered message's own ``Message-ID``.
        references: Its ``References``, as it carried them; empty for a thread's first.
    """

    thread_id: str
    message_id: str
    references: str


class GoogleLiaMailboxClient(GoogleGmailClient):
    """The Gmail client, bound to the connector type of LIA's own mailbox."""

    connector_type = ConnectorType.GOOGLE_LIA_MAILBOX

    async def send_owner_mail(
        self, mail: OwnerMail, *, answering: AnsweredMessage | None = None
    ) -> dict[str, Any]:
        """Send one e-mail to the mailbox's owner, once.

        Args:
            mail: The e-mail, its recipient included.
            answering: The message it replies to, in whose thread it goes; None for a
                new thread.

        Returns:
            The provider's answer (``id``, ``threadId``, ``labelIds``).

        Raises:
            ConnectorAPIError: The provider refused the send (status forwarded).
            ExternalServiceError: The answer was lost: the send is NOT tried again.
        """
        message = with_attachments(
            alternative_body(mail.html_body, mail.text_body), mail.attachments
        )
        message["To"] = self._encode_email_header(mail.to)
        message["Subject"] = _one_line(mail.subject)
        message["Message-ID"] = _one_line(mail.message_id)
        message["Auto-Submitted"] = _AUTO_REPLIED if answering else _AUTO_GENERATED
        if mail.sender:
            message["From"] = self._encode_email_header(mail.sender)
        if answering is not None:
            answered = _one_line(answering.message_id)
            message["In-Reply-To"] = answered
            message["References"] = _one_line(f"{answering.references} {answered}")
        response = await self._send_message(
            message,
            with_files=bool(mail.attachments),
            thread_id=answering.thread_id if answering else None,
        )
        logger.info(
            "lia_mailbox_mail_sent",
            user_id=str(self.user_id),
            message_id=response.get("id"),
            in_thread=answering is not None,
            files=len(mail.attachments),
        )
        return response

    # --- the senders of a person's own mailbox: refused here --------------------------

    async def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        cc: str | None = None,
        bcc: str | None = None,
        is_html: bool = False,
        attachments: Sequence[OutgoingAttachment] = (),
        *,
        single_attempt: bool = True,
    ) -> dict[str, Any]:
        """Refused: this mailbox writes to its owner alone (:meth:`send_owner_mail`)."""
        _refused("send_email")

    async def reply_email(
        self,
        message_id: str,
        body: str,
        reply_all: bool = False,
        is_html: bool = False,
        to: str | None = None,
        cc: str | None = None,
        attachments: Sequence[OutgoingAttachment] = (),
    ) -> dict[str, Any]:
        """Refused: this mailbox writes to its owner alone (:meth:`send_owner_mail`)."""
        _refused("reply_email")

    async def forward_email(
        self,
        message_id: str,
        to: str,
        body: str | None = None,
        cc: str | None = None,
        is_html: bool = False,
        include_attachments: bool = True,
        attachments: Sequence[OutgoingAttachment] = (),
    ) -> dict[str, Any]:
        """Refused: this mailbox writes to its owner alone (:meth:`send_owner_mail`)."""
        _refused("forward_email")

    async def send_draft(self, draft_id: str) -> dict[str, Any]:
        """Refused: a draft is sent to whoever it names (:meth:`send_owner_mail`)."""
        _refused("send_draft")


__all__ = ["AnsweredMessage", "GoogleLiaMailboxClient", "OnlyToItsOwner", "OwnerMail"]

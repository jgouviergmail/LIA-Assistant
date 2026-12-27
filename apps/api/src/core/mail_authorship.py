"""Who wrote a mail, as every model reads it — one annotation (ADR-412).

A mailbox holds what the person received AND what they wrote: Gmail's search covers the
Sent folder, a conversation holds both sides, a copy of one's own message lands in the
inbox. Until 2026-12-09 a model read « From: X » and guessed that X had written to the
person — on 2026-12-08 a proactive discussion told the owner a friend had sent them the
landing page THEY had sent that day.

So the side is decided once, by :func:`mail_authorship`: the mailbox's own word first —
an unsent draft (``DRAFT``), a sent message (``SENT``, which every provider's client
stamps wherever the folder says so) — then the sender's address against the person's own
(``OwnerIdentity.owns_address``), for a copy filed outside the Sent folder. Absent means
someone else wrote it, or nothing could tell. The words a model reads go through the
annotation projection (``core/annotation_projection``), like a reply state. Pure: no
I/O, importable by any layer.

Sending and receiving are two facts. A message the person sent to themselves — Gmail keeps
it once, labelled ``SENT`` and ``INBOX``; Outlook and iCloud file a copy in the inbox — is
theirs AND received: told only « who sent it », a response model left it out of « my 5
latest received e-mails » and showed 4 (2026-12-26). So a message the person wrote and is
among the recipients of says so (``SENT_TO_SELF``), and the two sides are read through
:func:`owner_sent` and :func:`owner_received`, never a comparison with one member.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from enum import StrEnum
from typing import Final

from src.core.mail_vocabulary import DRAFT_LABEL, SENT_LABEL, labels_of

#: The key a message carries its authorship under.
MAIL_AUTHORSHIP_KEY: Final = "mail_authorship"


class MailAuthorship(StrEnum):
    """Which of the person's own messages a mail is; a mail someone else wrote has none."""

    SENT_BY_OWNER = "sent_by_owner"
    #: Sent by the person, who is also among its recipients: received as well.
    SENT_TO_SELF = "sent_to_self"
    OWNER_DRAFT = "owner_draft"


#: What a model is told of each authorship (technical English, like a reply state). « The
#: account owner », never « the person »: a relationship debrief calls its contact so.
_SAID: Final[Mapping[MailAuthorship, str]] = {
    MailAuthorship.SENT_BY_OWNER: "the account owner, who sent it",
    # The rule rides with the fact: told « who sent it to themselves » alone, the production
    # model still left the note out of « my received e-mails » 6 times in 6 (2026-12-26).
    MailAuthorship.SENT_TO_SELF: (
        "the account owner, who sent it to themselves: e-mail they received in their own"
        " inbox, counted with their received mail"
    ),
    MailAuthorship.OWNER_DRAFT: "the account owner, a draft never sent",
}

#: The headers that name a message's recipients, in the ``EmailMessage`` vocabulary.
_RECIPIENT_FIELDS: Final = ("to", "cc", "bcc")


def mail_authorship(
    message: Mapping[str, object], owns_address: Callable[[str | None], bool]
) -> MailAuthorship | None:
    """Whether the person wrote a message, whether they sent it, and to themselves.

    Args:
        message: A message in the ``EmailMessage`` vocabulary.
        owns_address: Whether a header names one of the person's own addresses.

    Returns:
        The authorship; None for a message someone else wrote, or when nothing tells.
    """
    labels = labels_of(message)
    if DRAFT_LABEL in labels:
        return MailAuthorship.OWNER_DRAFT
    sender = message.get("from")
    wrote = SENT_LABEL in labels or (isinstance(sender, str) and owns_address(sender))
    if not wrote:
        return None
    if any(_names_owner(message.get(field), owns_address) for field in _RECIPIENT_FIELDS):
        return MailAuthorship.SENT_TO_SELF
    return MailAuthorship.SENT_BY_OWNER


def _names_owner(header: object, owns_address: Callable[[str | None], bool]) -> bool:
    """Whether a recipients header names one of the person's own addresses."""
    return isinstance(header, str) and owns_address(header)


def owner_sent(authorship: MailAuthorship | None) -> bool:
    """Whether the person sent the message: to others, to themselves, or both.

    Args:
        authorship: What :func:`mail_authorship` or :func:`read_mail_authorship` answered.

    Returns:
        True for a message the person sent; False for a draft and for anyone else's mail.
    """
    return authorship in (MailAuthorship.SENT_BY_OWNER, MailAuthorship.SENT_TO_SELF)


def owner_received(authorship: MailAuthorship | None) -> bool:
    """Whether the message reached the person: someone else's, or one they sent themselves.

    A message nothing tells the side of is received: only what the person is KNOWN to have
    written without receiving it (sent to others alone, a draft) is not.

    Args:
        authorship: What :func:`mail_authorship` or :func:`read_mail_authorship` answered.

    Returns:
        True for mail the person received.
    """
    return authorship is None or authorship is MailAuthorship.SENT_TO_SELF


def read_mail_authorship(value: object) -> MailAuthorship | None:
    """The authorship a stored annotation names, or None when it names none."""
    if not isinstance(value, str):
        return None
    try:
        return MailAuthorship(value)
    except ValueError:
        return None


def mail_authorship_view(value: object, now: datetime | None = None) -> dict[str, str] | None:
    """What a model is told of one annotation.

    Args:
        value: A stored annotation.
        now: Unused: an authorship does not age. Kept for the annotation contract.

    Returns:
        ``{"status": …, "summary": …}`` — the shape of a reply state's view, so every
        serializer, a voice's included, says it; None when the value is no annotation.
    """
    authorship = read_mail_authorship(value)
    if authorship is None:
        return None
    return {"status": authorship.value, "summary": f"written by {_SAID[authorship]}"}


def mail_authorship_fields(value: object) -> dict[str, str]:
    """The annotation as one field of a compact record; empty when it says nothing.

    Args:
        value: A stored annotation.

    Returns:
        ``{"written_by": …}``, or an empty mapping for a mail someone else wrote.
    """
    authorship = read_mail_authorship(value)
    return {"written_by": _SAID[authorship]} if authorship is not None else {}


def mail_authorship_text(value: object, now: datetime | None = None) -> str:
    """The one-line form of :func:`mail_authorship_view`; empty when it says nothing.

    Args:
        value: A stored annotation.
        now: Unused: an authorship does not age. Kept for the annotation contract.

    Returns:
        ``Written by: …``, or an empty string for no annotation.
    """
    authorship = read_mail_authorship(value)
    return f"Written by: {_SAID[authorship]}" if authorship is not None else ""


__all__ = [
    "MAIL_AUTHORSHIP_KEY",
    "MailAuthorship",
    "mail_authorship",
    "mail_authorship_fields",
    "mail_authorship_text",
    "mail_authorship_view",
    "owner_received",
    "owner_sent",
    "read_mail_authorship",
]

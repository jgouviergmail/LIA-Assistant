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
    OWNER_DRAFT = "owner_draft"


#: What a model is told of each authorship (technical English, like a reply state). « The
#: account owner », never « the person »: a relationship debrief calls its contact so.
_SAID: Final[Mapping[MailAuthorship, str]] = {
    MailAuthorship.SENT_BY_OWNER: "the account owner, who sent it",
    MailAuthorship.OWNER_DRAFT: "the account owner, a draft never sent",
}


def mail_authorship(
    message: Mapping[str, object], owns_address: Callable[[str | None], bool]
) -> MailAuthorship | None:
    """Whether the person wrote a message, and whether they sent it.

    Args:
        message: A message in the ``EmailMessage`` vocabulary.
        owns_address: Whether a header names one of the person's own addresses.

    Returns:
        The authorship; None for a message someone else wrote, or when nothing tells.
    """
    labels = labels_of(message)
    if DRAFT_LABEL in labels:
        return MailAuthorship.OWNER_DRAFT
    if SENT_LABEL in labels:
        return MailAuthorship.SENT_BY_OWNER
    sender = message.get("from")
    if isinstance(sender, str) and owns_address(sender):
        return MailAuthorship.SENT_BY_OWNER
    return None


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
    "read_mail_authorship",
]

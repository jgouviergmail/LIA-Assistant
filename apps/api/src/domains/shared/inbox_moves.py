"""Mails the person sent out of the inbox, or back into it, through LIA (owner request 2026-12-03).

The inbox analysis judges the inbox alone, and learned what left it at its next read of the
mailbox only: a mail the person deleted in the Tools stayed in its panel until then. The doors
where a mail moves by the person's hand — the Tools' acts (``workbench.mail_acts``) and the
assistant's confirmed ones — say it here at once. Those domains cannot import the analysis (it
reads the Tools' doors): the analysis installs its listener at import, and a move with no listener
(the analysis not mounted) is nobody's business.

A label of the person's own put on mails by LIA's hand (the Tools, the assistant) is said here
too: the analysis' proposal of a label for those mails is settled — they are filed (owner request
2026-12-12). A label is not a move: the mail stays in the inbox. And a label or folder of the
person's own made, renamed or deleted by LIA's hand is said here, naming no mail: the analysis
keeps their listing an hour per mailbox, and forgets it then.

A move is out of the inbox wherever it goes but the inbox itself — every provider agrees: Gmail
takes the inbox's label off whatever label it adds, Graph and IMAP move the item — and a mail
deleted for good is out of it too. The mailbox is named as the analysis names it: the client's
connector and the account it reads (``content_source_binding``). The listener's failure is never
the act's: the mail moved, and the analysis' next read of the mailbox says the same thing later.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from uuid import UUID

import structlog

from src.core.content_source import content_source_binding

logger = structlog.get_logger(__name__)

#: The one place a move brings a mail INTO the inbox (``mail_moves.MailPlaceRole``).
INBOX_ROLE = "inbox"


@dataclass(frozen=True, slots=True)
class InboxMoves:
    """What one act did to the inbox of one mailbox.

    Attributes:
        user_id: Whose mailbox.
        provider: The connector that read it (a ``ConnectorType`` value).
        binding: The account its client read (``content_source_binding``).
        left: The mails that left the inbox, by the ids they had in it.
        back: The mails that came into it, by their ids now.
        labelled: The mails given a label of the person's own, by their ids.
        labels_changed: A label or folder of the person's own was made, renamed or deleted.
    """

    user_id: UUID
    provider: str
    binding: str
    left: tuple[str, ...] = ()
    back: tuple[str, ...] = ()
    labelled: tuple[str, ...] = ()
    labels_changed: bool = False


def _mailbox(client: object) -> tuple[str, str]:
    """The mailbox a client reads: its connector's value and the account it reads."""
    kind = getattr(client, "connector_type", None)
    return str(getattr(kind, "value", kind) or ""), content_source_binding(client)


def moved_to(
    user_id: UUID,
    client: object,
    *,
    role: str | None,
    moved: Iterable[tuple[str, str | None]],
) -> InboxMoves:
    """What a move did to the inbox: into it when it went there, out of it anywhere else.

    Args:
        user_id: Whose mailbox.
        client: The mail client that moved them.
        role: The role of the place the mails went to; None for a folder of the person's own.
        moved: Each mail moved, by its id before the move and its id after (None when the
            provider does not say, its id then unchanged as far as anyone knows).

    Returns:
        The mails that left, by their old ids, or the mails that came back, by their new ones.
    """
    provider, binding = _mailbox(client)
    pairs = tuple(moved)
    if role == INBOX_ROLE:
        back = tuple(new or old for old, new in pairs)
        return InboxMoves(user_id, provider, binding, back=back)
    return InboxMoves(user_id, provider, binding, left=tuple(old for old, _ in pairs))


def deleted_from(user_id: UUID, client: object, message_ids: Iterable[str]) -> InboxMoves:
    """Mails deleted — to the trash or for good —, out of the inbox wherever they were.

    Args:
        user_id: Whose mailbox.
        client: The mail client that deleted them.
        message_ids: The mails deleted, by their ids before.

    Returns:
        The mails that left the inbox.
    """
    provider, binding = _mailbox(client)
    return InboxMoves(user_id, provider, binding, left=tuple(message_ids))


def labelled_with(user_id: UUID, client: object, message_ids: Iterable[str]) -> InboxMoves:
    """Mails given a label of the person's own: still in the inbox, filed.

    Args:
        user_id: Whose mailbox.
        client: The mail client that labelled them.
        message_ids: The mails labelled.

    Returns:
        The mails labelled.
    """
    provider, binding = _mailbox(client)
    return InboxMoves(user_id, provider, binding, labelled=tuple(message_ids))


def relabelled(user_id: UUID, client: object) -> InboxMoves:
    """A label or folder of the person's own made, renamed or deleted: their listing changed.

    Args:
        user_id: Whose mailbox.
        client: The mail client that changed it.

    Returns:
        The change, naming no mail.
    """
    provider, binding = _mailbox(client)
    return InboxMoves(user_id, provider, binding, labels_changed=True)


InboxListener = Callable[[InboxMoves], Awaitable[None]]
#: No listener: the analysis is not mounted, and a move is nobody's business (a unit test's start).
_NOBODY: InboxListener | None = None
_listener: InboxListener | None = _NOBODY


def install_inbox_listener(listener: InboxListener) -> None:
    """The inbox analysis installs its listener once, when its routes are mounted."""
    global _listener  # noqa: PLW0603 — one seam, installed by its owner at import
    _listener = listener


async def note_inbox_moves(moves: InboxMoves) -> None:
    """Say what an act did to the inbox; never raises, never fails the act it follows.

    Args:
        moves: The mails that left the inbox and came into it.
    """
    if _listener is None or not (
        moves.left or moves.back or moves.labelled or moves.labels_changed
    ):
        return
    try:
        await _listener(moves)
    except Exception as failure:  # noqa: BLE001 — the act stands; the next read says it later
        logger.warning("inbox_moves_not_noted", error_type=type(failure).__name__)


__all__ = [
    "INBOX_ROLE",
    "InboxListener",
    "InboxMoves",
    "deleted_from",
    "install_inbox_listener",
    "labelled_with",
    "moved_to",
    "note_inbox_moves",
    "relabelled",
]

"""The e-mail of the person's a turn answers, as the agents read it (spec 2026-12-23, §6).

Set by the mailbox turn's runner around the whole run
(``infrastructure/scheduler/mailbox_turn_run.py``), never by a caller inside it, and read
by the archive: every row the turn writes says which e-mail started it
(``run_origin.with_origin_stamp``).

That the answer leaves as an e-mail is the SURFACE's to say (``AnswerSurface.EMAIL``):
this context names the message alone.

A ``ContextVar``: the graph's tasks inherit it, and no singleton holds it (per-request state
never lives on ``self``).
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class MailboxTurn:
    """The e-mail a turn answers.

    Attributes:
        message_id: The id of its row in the mailbox's ledger — an identifier, never the
            provider's own, an address or a word of the message.
    """

    message_id: UUID


mailbox_turn_ctx: ContextVar[MailboxTurn | None] = ContextVar("mailbox_turn", default=None)


def current_mailbox_turn() -> MailboxTurn | None:
    """The e-mail this turn answers.

    Returns:
        The context, or None in every turn an e-mail did not start.
    """
    return mailbox_turn_ctx.get()

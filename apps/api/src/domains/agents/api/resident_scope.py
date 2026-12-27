"""What a turn knows of the model that may hold its account (spec 2026-12-22).

Two facts, and neither replaces the other:

- the SESSION of a lived-in account the turn belongs to, set by the resident's door around
  the whole turn (``agents/api/resident_gateway.py``), inside the turn's own task, never by a
  caller inside it. The archive stamps every row with it (``run_origin.with_origin_stamp``),
  and the draft executor files a card the account's holder answers as the holder's own kind
  of approval, never as a person's (``services/draft_executor.py``);
- the ACCOUNT being lived in, read once where every turn is admitted
  (``AgentService.stream_chat_response``). A routine the resident created, a ticket's run or
  a message come from a channel belong to no session, and what they send leaves the same
  account: it says a model wrote it (``authority/disclosure.py``).

That an answer is read as plain text is the SURFACE's to say (``AnswerSurface.RESIDENT``):
this context names the holder alone. The agents know nothing else of the resident — its
domain and theirs meet through ports (``infrastructure/resident``).

``ContextVar``: the graph's tasks inherit them, and no singleton holds them (per-request
state never lives on ``self``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from uuid import UUID

from src.infrastructure.resident.lived_in_account import account_is_lived_in

resident_turn_ctx: ContextVar[UUID | None] = ContextVar("resident_turn", default=None)
lived_in_turn_ctx: ContextVar[bool] = ContextVar("lived_in_turn", default=False)


def current_resident_session() -> UUID | None:
    """The resident's session that started this turn.

    Returns:
        The session's id — an identifier of the administrator's journal, never a word —,
        or None in every turn a lived-in account's holder did not start.
    """
    return resident_turn_ctx.get()


def a_model_speaks() -> bool:
    """Whether what this turn sends leaves an account no person holds.

    Returns:
        True in every turn of a lived-in account, and in a session of its holder even once
        the account was switched off under it: what that session still writes is a model's.
    """
    return lived_in_turn_ctx.get() or current_resident_session() is not None


@asynccontextmanager
async def account_holder_scope(user_id: UUID) -> AsyncIterator[None]:
    """Say for a whole turn whether its account is lived in, read once at its start.

    Args:
        user_id: The turn's account.
    """
    held = lived_in_turn_ctx.set(await account_is_lived_in(user_id))
    try:
        yield
    finally:
        lived_in_turn_ctx.reset(held)

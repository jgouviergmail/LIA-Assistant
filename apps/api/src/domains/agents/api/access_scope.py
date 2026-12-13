"""The person's own device a turn answers, as the agents read it (external access).

Set by the external-access runner around the whole run (spec 2026-11-29), never by a caller
inside it, and read by:

- the turn's catalogue: a ``read`` key is offered no tool that acts (:func:`reads_only`,
  ``services/turn_catalogue``);
- the archive: every row the turn writes says which key it came through
  (``run_origin.with_origin_stamp``);
- the response prompt: the answer's plain surface and the « concise answers » option;
- the draft cards: a result said in one line where the key asks for concise answers
  (``drafts/card_html.card_surface``).

A ``ContextVar``: the graph's tasks inherit it, and no singleton holds it (per-request state
never lives on ``self``).
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from src.core.access_levels import AccessLevel, level_allows_acts


@dataclass(frozen=True, slots=True)
class ExternalAccessContext:
    """The key a turn came through."""

    grant_id: UUID
    kind: str
    level: AccessLevel
    concise: bool


external_access_ctx: ContextVar[ExternalAccessContext | None] = ContextVar(
    "external_access", default=None
)


def current_external_access() -> ExternalAccessContext | None:
    """The key this turn came through.

    Returns:
        The context, or None in every turn a device did not start.
    """
    return external_access_ctx.get()


def concise_answers() -> bool:
    """Whether this turn answers a device whose key asks for concise answers.

    Returns:
        True inside a turn a key with « concise answers » started; False everywhere else.
    """
    access = external_access_ctx.get()
    return access is not None and access.concise


def reads_only() -> bool:
    """Whether this turn may be offered no tool that acts.

    Returns:
        True inside a turn a ``read`` key started; False everywhere else.
    """
    access = external_access_ctx.get()
    return access is not None and not level_allows_acts(access.level)

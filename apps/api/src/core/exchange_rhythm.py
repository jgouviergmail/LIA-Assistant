"""How a person exchanges with LIA, and what the ReAct loop shapes its prompt for (ADR-311).

A ReAct turn's prompt can be shaped for the NEXT turn or for this one alone:

- **frequent** exchanges bind every tool, place the turn's context after the
  question and drop the history by blocks, so that a turn following soon after
  reads the previous one back from the provider's prompt cache (ADR-308,
  ADR-309) — a heavier first turn, cheaper turns after it;
- **occasional** exchanges keep the relevance selection (ADR-293), whose cost
  does not depend on how soon the next turn comes.

The three effects travel together: measured on 396 real turns (ADR-308), the
context after the question pays only when every tool is bound, and the history
blocks only when the prefix before them is read again. A fourth follows the same
choice for a turn a person waits for: the prefix's cross-turn read points live
the provider's extended lifetime (``react_turn_layout.extended_cache_horizon``,
ADR-362).

The account stores the person's choice (``users.exchange_rhythm``); an account
that never chose follows ``REACT_CROSS_TURN_CACHE_ENABLED``, the operator's
default. This module is the one reader of that setting (guarded).

Frequent exchanges need a model that takes every tool (ADR-404): one that defers
tool loading, or one whose window holds the whole catalogue within the eager ceiling
a turn applies — the operator's cap lowered to the model's (``core.tool_capacity``). With any other model the effective rhythm is
occasional, whatever was chosen: the choice stays stored (a switch removes the
capability, never the record) and comes back with a model that can.
"""

from __future__ import annotations

from enum import StrEnum

from src.core.config import settings
from src.core.tool_capacity import frequent_exchanges_supported

__all__ = ["ExchangeRhythm", "effective_exchange_rhythm", "frequent_exchanges_supported"]


class ExchangeRhythm(StrEnum):
    """The two rhythms a person can declare, as they are stored."""

    FREQUENT = "frequent"
    OCCASIONAL = "occasional"


_STORED_VALUES = frozenset(rhythm.value for rhythm in ExchangeRhythm)


def effective_exchange_rhythm(stored: str | None) -> ExchangeRhythm:
    """The rhythm a turn runs with: the person's choice, else the instance default.

    Reads are forgiving: a missing or unreadable value follows the default rather
    than failing a turn. Writes are strict (the API schema accepts the two values
    only, and frequent only while the ReAct model can take every tool). Frequent
    is withdrawn while the ReAct slot's model cannot take every tool (ADR-404).

    Args:
        stored: ``users.exchange_rhythm`` as stored, or None when never chosen.

    Returns:
        The effective rhythm.
    """
    if stored is not None and stored in _STORED_VALUES:
        chosen = ExchangeRhythm(stored)
    elif settings.react_cross_turn_cache_enabled:
        chosen = ExchangeRhythm.FREQUENT
    else:
        chosen = ExchangeRhythm.OCCASIONAL
    if chosen is ExchangeRhythm.FREQUENT and not frequent_exchanges_supported():
        return ExchangeRhythm.OCCASIONAL
    return chosen

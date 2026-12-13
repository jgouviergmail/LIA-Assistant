"""What the person said again is evidence about a rule (J7, ADR-079 amendment 2026-12-10).

The consolidation reads the last days of the exchange history as one block, and each
line of the PERSON carries a short reference (``x1``, ``x2``…); LIA's own lines carry
none — LIA's words prove nothing of the person. An ``update`` of the consolidation may
cite references as a RECURRENCE: the person said or did again what an unchanged rule
encodes (``evidence``), or the opposite (``contradiction``).

What code decides, without a second model:

- a reference names a line of THIS pass's block, or the action is dropped;
- an exchange said before the rule was written cannot prove it: a rule is never
  confirmed by the exchange it comes from;
- each exchange is recorded once per rule version (``exchange:<id>``), whichever pass
  cites it again.

Whether the line truly restates the rule is the consolidation's reading, like a
reaction is the extraction's: the structure bounds what it may cite, never its sense.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from src.domains.journals.constants import JOURNAL_RECURRENCE_EVENT_PREFIX

__all__ = [
    "NOTHING_CITED",
    "RECURRENCE_REFERENCE",
    "CitedExchange",
    "recurrence_event_key",
    "recurrence_refusal",
    "reference",
]

#: A reference as the block writes it: ``x`` then a positive number.
RECURRENCE_REFERENCE = re.compile(r"x[1-9]\d{0,4}")


@dataclass(frozen=True, slots=True)
class CitedExchange:
    """An exchange of the person's that a reference of the block names.

    Attributes:
        exchange_id: The history row (``exchange_history.id``).
        written_at: When it was said (UTC).
    """

    exchange_id: UUID
    written_at: datetime


#: What a pass with no history block cites: nothing, so every recurrence is refused.
NOTHING_CITED: Mapping[str, CitedExchange] = MappingProxyType({})


def reference(index: int) -> str:
    """The reference of the ``index``-th line of the person in a block (from 1)."""
    return f"x{index}"


def recurrence_event_key(exchange_id: UUID) -> str:
    """The evidence key a recurrence is recorded under: one per exchange and rule version."""
    return f"{JOURNAL_RECURRENCE_EVENT_PREFIX}{exchange_id}"


def recurrence_refusal(
    refs: Sequence[str], rule_created_at: datetime, cited: Mapping[str, CitedExchange]
) -> str | None:
    """Why these references cannot prove the rule, or None when they can.

    Args:
        refs: The references an update cites.
        rule_created_at: When the rule was written.
        cited: The references of this pass's block.

    Returns:
        A fixed reason (never the words cited), or None.
    """
    for ref in refs:
        exchange = cited.get(ref)
        if exchange is None:
            return "a recurrence cites a line the history block did not show"
        if exchange.written_at <= rule_created_at:
            return "a rule is never confirmed by what was said before it was written"
    return None

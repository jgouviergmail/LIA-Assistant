"""What the person said again is evidence about a rule (J7, ADR-079 amendment 2026-12-10).

The consolidation reads the last days of the exchange history as one block, and each
line of the PERSON carries a short reference (``x1``, ``x2``…); LIA's own lines carry
none — LIA's words prove nothing of the person. An ``update`` of the consolidation may
cite references as a RECURRENCE: the person said or did again what an unchanged rule
encodes (``evidence``), or the opposite (``contradiction``).

What code decides, without a second model:

- a reference names a line of THIS pass's block, or the action is dropped;
- an exchange said before the rule was written cannot prove it: a rule is never
  confirmed by the exchange it comes from. Cited beside later lines it is left out and
  they are recorded (``maintenance_actions.repair_maintenance``); cited alone, the
  action is dropped;
- each exchange is recorded once for an entry (``exchange:<id>``), whichever pass cites
  it again and whatever the entry's later versions: what was counted for words the
  entry no longer holds is not counted again for the new ones (``evidence.py``);
- a reference names a line of ONE pass's block: written in an entry's words it points
  nowhere once the pass is over, so a group of references is removed from them.

Whether the line truly restates the rule is the consolidation's reading, like a
reaction is the extraction's: the structure bounds what it may cite, never its sense.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Final
from uuid import UUID

from src.domains.journals.constants import JOURNAL_RECURRENCE_EVENT_PREFIX

__all__ = [
    "LINE_NOT_IN_THE_BLOCK",
    "NOTHING_CITED",
    "RECURRENCE_REFERENCE",
    "SAID_BEFORE_THE_RULE",
    "CitedExchange",
    "lines_after_the_rule",
    "recurrence_event_key",
    "recurrence_refusal",
    "reference",
    "strip_reference_groups",
]

#: A reference as the block writes it: ``x`` then a positive number.
RECURRENCE_REFERENCE = re.compile(r"x[1-9]\d{0,4}")
#: The most references one bracketed group holds to be read as a citation left in prose:
#: above every published cap of references an action cites.
_REFERENCE_GROUP_MAX = 40
#: A bracketed group holding references and nothing else — « (x2, x5) », « [x3] » — with
#: the blank before it. Every quantifier is bounded: reading a text stays linear
#: whatever it holds (ADR-326).
_REFERENCE_GROUP = re.compile(
    r"[ \t]?[(\[] ?"
    + RECURRENCE_REFERENCE.pattern
    + r"(?: ?[,;] ?"
    + RECURRENCE_REFERENCE.pattern
    + r"){0,"
    + str(_REFERENCE_GROUP_MAX - 1)
    + r"} ?[)\]]"
)


def strip_reference_groups(words: str) -> str:
    """The words without the groups of block references a model left in them.

    A reference names a line of ONE pass's block: in a title or a content it points
    nowhere once the pass is over, and a later pass would read it against another
    block. The citation lives in the field that carries it; a group written in the
    words is removed (a repair, ADR-184). A reference outside a group of its own is left:
    nothing says it is one.

    Args:
        words: A title or a content as the model wrote it.

    Returns:
        The words as written when they hold no group, else without the groups.
    """
    cleaned = _REFERENCE_GROUP.sub("", words)
    return words if cleaned == words else cleaned.strip()


@dataclass(frozen=True, slots=True)
class CitedExchange:
    """An exchange of the person's that a reference of the block names.

    Attributes:
        exchange_id: The history row (``exchange_history.id``).
        written_at: When it was said (UTC).
        fresh: Whether the block marked it as said since the last review — what an
            observation of the consolidation needs one of (``journals/cold_review.py``).
            False when the pass reviews nothing.
    """

    exchange_id: UUID
    written_at: datetime
    fresh: bool = False


#: What a pass with no history block cites: nothing, so every recurrence is refused.
NOTHING_CITED: Mapping[str, CitedExchange] = MappingProxyType({})
#: The fixed reasons a recurrence is refused for — never the words it cited.
LINE_NOT_IN_THE_BLOCK: Final = "a recurrence cites a line the history block did not show"
SAID_BEFORE_THE_RULE: Final = "a rule is never confirmed by what was said before it was written"


def reference(index: int) -> str:
    """The reference of the ``index``-th line of the person in a block (from 1)."""
    return f"x{index}"


def recurrence_event_key(exchange_id: UUID) -> str:
    """The evidence key a recurrence is recorded under: one per exchange, for an entry."""
    return f"{JOURNAL_RECURRENCE_EVENT_PREFIX}{exchange_id}"


def lines_after_the_rule(
    refs: Sequence[str], rule_created_at: datetime, cited: Mapping[str, CitedExchange]
) -> list[str] | None:
    """The references that can prove the rule, in the order cited.

    A line said before the rule was written — the lines a note came from, first of all —
    is a real line of the person, merely too old to prove it: it is left out, and what
    remains may be recorded. A reference naming no line of the block is another matter:
    nothing certifies a reading of nothing.

    Args:
        refs: The references an update cites.
        rule_created_at: When the rule was written.
        cited: The references of this pass's block.

    Returns:
        The references of the lines said after the rule was written, or None when a
        reference names no line of the block.
    """
    later: list[str] = []
    for ref in refs:
        exchange = cited.get(ref)
        if exchange is None:
            return None
        if exchange.written_at > rule_created_at:
            later.append(ref)
    return later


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
    later = lines_after_the_rule(refs, rule_created_at, cited)
    if later is None:
        return LINE_NOT_IN_THE_BLOCK
    if len(later) < len(refs):
        return SAID_BEFORE_THE_RULE
    return None

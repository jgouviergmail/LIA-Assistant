"""What the consolidation notes of what was said (cold review, ADR-079 amendment 2026-12-22).

A turn's extraction reads its LAST message: it cannot see a need that comes back across
discussions, nor how an exchange unfolded over several turns. The consolidation reads the
last days of the exchange history as one block, steps back, and may write what the turns
left unwritten — as an OBSERVATION (L0), never as a directive: a note enters the journal
at the bottom of the ladder, never injected into a turn, and a later pass may promote it.

What code decides, without a second model:

- a note cites the lines of the PERSON it was observed in, by the references of THIS
  pass's block — LIA's lines carry none, so nothing LIA said can ground a note;
- at least one of those lines was said since the last review: a line can ground a note in
  one pass only, so a pass that reads nothing new notes nothing and the same week read
  again is not noted again;
- a note is an observation: it is filed at L0 whatever level it asked for
  (``consolidation_output.MaintenanceAction``), and whatever form its words took — what
  was seen is never lost for its form;
- an observation is not rewritten as a directive without its promotion: the words of a
  rule are read by their form (``reads_as_directive``) and wait for the level
  (``maintenance_actions``);
- a pass writes at most the published number of notes (``admit_maintenance``).

Whether the lines truly show what the note says is the consolidation's reading: the
structure bounds what may be cited, never its sense — as for a recurrence.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from src.domains.journals.recurrence import CitedExchange

__all__ = [
    "LINE_NOT_SHOWN",
    "NOTHING_NEW_CITED",
    "PAST_THE_NOTES_OF_A_PASS",
    "WRITTEN_AS_A_DIRECTIVE",
    "ReviewWindow",
    "observation_refusal",
    "reads_as_directive",
]

#: The fixed reasons a note is dropped for — never the words it carried.
LINE_NOT_SHOWN: Final = "an observation cites a line the history block did not show"
NOTHING_NEW_CITED: Final = "an observation cites at least one line said since the last review"
PAST_THE_NOTES_OF_A_PASS: Final = "an observation past the notes one pass may write"
#: Why a rewrite of an observation is refused: the words of a rule come with its level.
WRITTEN_AS_A_DIRECTIVE: Final = "an observation takes the words of a directive by its promotion"

#: The two turns of the operational format the prompts teach (``WHEN … -> DO …``): the
#: opening mark, then an arrow and its ``DO``. The marks are the prompts' own, in
#: capitals whatever the language of the words around them.
_WHEN: Final = re.compile(r"\bWHEN\b")
_TURNED_INTO_DO: Final = re.compile(r"(?:->|=>|→|⇒)\s{0,8}DO\b")


@dataclass(frozen=True, slots=True)
class ReviewWindow:
    """What a pass reviews: the lines said after the last one it settled.

    Attributes:
        since: When the account was last consolidated (the instant that pass READ at);
            None when it never was — every line is then new.
    """

    since: datetime | None

    def holds(self, written_at: datetime) -> bool:
        """Whether a line said at ``written_at`` is new to this review."""
        return self.since is None or written_at > self.since


def observation_refusal(refs: Sequence[str], cited: Mapping[str, CitedExchange]) -> str | None:
    """Why these references cannot ground a note, or None when they can.

    Args:
        refs: The references the note cites.
        cited: The references of this pass's block.

    Returns:
        A fixed reason (never the words cited), or None.
    """
    shown = [cited.get(ref) for ref in refs]
    if any(exchange is None for exchange in shown):
        return LINE_NOT_SHOWN
    if not any(exchange.fresh for exchange in shown if exchange is not None):
        return NOTHING_NEW_CITED
    return None


def reads_as_directive(words: str) -> bool:
    """Whether the words take the operational format of a directive.

    The format every prompt teaches for a rule is ``WHEN [trigger] -> DO [action]``,
    its three marks written as they stand whatever the language of the rest. Words that
    open a ``WHEN`` and later turn it into a ``DO`` with an arrow are a rule; an
    observation says what was seen and never takes that turn. Prose that merely holds
    one of the marks (a quoted « DO NOT », a capitalised question) is no directive.

    The reading is two forward scans with a bounded blank between the arrow and its
    ``DO``: it stays proportional to the length of the words (ADR-326).

    Args:
        words: A content as the model wrote it.

    Returns:
        True when the words read as a directive.
    """
    opened = _WHEN.search(words)
    return opened is not None and _TURNED_INTO_DO.search(words, opened.end()) is not None

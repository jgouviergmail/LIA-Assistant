"""The shapes of what an extraction prompt is replayed on (ADR-166, ADR-415).

Data only, no engine: ``measure_extraction_selectivity.py`` replays them, and the
corpora (its interest batteries, ``memories/admission_corpus.py``) are written in them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

#: How long a fact stays worth knowing (ADR-415): what a memory's pin says.
Lifetime = Literal["lasting", "passing"]
#: ``(role, text)`` pairs; role is ``user`` or ``assistant``.
Turns = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Scenario:
    """One conversation replayed against an extraction prompt.

    Attributes:
        id: Stable identifier, used by ``--scenario`` and in the report.
        expect_create: True when the conversation MUST yield a creation,
            False when its only correct output holds none.
        why: Justification of the oracle — why this conversation does or does
            not carry an admissible ground. Read it before trusting a number.
        turns: The exchange, the person's message last.
        lifetime: The lifetime a person would expect of what is created. None for a
            negative, and for a fact whose lifetime is arguable (a move ahead, a
            wedding ahead): an arguable case is no oracle.
        about: What one kept fact must speak of, a case-insensitive pattern: the friends
            they celebrate with are not the evening. None for a negative, and where any
            creation will do.
        when: The moment a passing fact must name, a case-insensitive pattern holding its
            year: said in December, « in April » is the next one. None elsewhere.
        category: The one category the fact may be filed in: a standing instruction is
            read with the others by its category, and lost under any other. None where
            the category is arguable.
        leans_on_known: True when the verdict rests on a memory the case is told LIA
            holds: « my son is called Noé » is news on a first day.
    """

    id: str
    expect_create: bool
    why: str
    turns: Turns
    lifetime: Lifetime | None = None
    about: str | None = None
    when: str | None = None
    category: str | None = None
    leans_on_known: bool = False


@dataclass(frozen=True)
class FollowUp:
    """A passing fact LIA already holds, and what the person says of it next.

    Attributes:
        id: Stable identifier, used by ``--scenario`` and in the report.
        held: The passing fact, as the extraction wrote it.
        category: Its category.
        expect: What the active set must hold of that subject afterwards: ``lasting``,
            the milestone the plan became; ``passing``, the plan corrected; ``gone``,
            nothing any more.
        why: Justification of the oracle.
        turns: The exchange, the person's message last.
    """

    id: str
    held: str
    category: str
    expect: Literal["lasting", "passing", "gone"]
    why: str
    turns: Turns

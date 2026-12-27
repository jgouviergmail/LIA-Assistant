"""A memory's pin protects it from forgetting, and from nothing else (ADR-405, ADR-415).

Two kinds of automated act may take a memory out of the active set without the
person asking:

- **forgetting**: a passing fact nothing recalled for its owner's count of days fades
  (``forgetting.forget_passing_facts``), restorable while the trail keeps it;
- **maintenance**: the extraction corrects a fact (``supersede_with_update``) or
  retires one that stopped being true (``invalidate_memory``), and the daily
  consolidation merges two near-duplicates.

The pin answers the first alone. A correction and a retirement reach every memory,
pinned or not, whatever its category: a pinned directive is corrected, and retired on
an explicit revocation, like any fact. No maintenance removes a pin, and two may give
one: the correction of a passing fact that says something lasting (the exam became a
licence), and the merge of two memories one of which was pinned.

The pin is decided at birth (ADR-415), and the person changes it afterwards:

- a directive (``procedural``) is always pinned: the person dictated it, it is never
  judged, and no write door leaves it unpinned (``pin_for``; the one door of the pin,
  ``management_commands.set_locked_memory_pin``, refuses to remove it);
- whatever the person creates themselves (the settings form, a creation card they
  confirm, an import that states no pin) is born pinned;
- a fact the extraction learns is born with the lifetime the native judgement read;
  where it decided nothing (switched off, failed, unsure), with the one the extraction
  stated; where nobody said anything, pinned: a lasting fact that fades is the grave
  error, a passing one that stays only costs room.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.memories.models import MemoryCategory

__all__ = [
    "FACT_CATEGORIES",
    "PINNED_AT_CREATION",
    "is_directive",
    "pin_after_correction",
    "pin_at_birth",
    "pin_for",
    "stated_lasting",
]

#: The pin of whatever the person creates themselves, and of any memory nothing judged.
PINNED_AT_CREATION: Final[bool] = True

#: Every category but the directives': what a search chooses among once the directives
#: are read whole (``memory_injection``).
FACT_CATEGORIES: Final[tuple[str, ...]] = tuple(
    category.value for category in MemoryCategory if category is not MemoryCategory.PROCEDURAL
)


def is_directive(category: str | None) -> bool:
    """Whether a category is the directives' (rules the person dictated to the assistant).

    Args:
        category: A memory's category, or None when unknown.

    Returns:
        True for ``procedural`` alone.
    """
    return category == MemoryCategory.PROCEDURAL.value


def pin_for(category: str | None, requested: bool) -> bool:
    """The pin a memory holds once written: a directive is pinned whatever is requested.

    The one rule of every write door (the constructor, an edit, an import), so no door
    can leave a directive unpinned.

    Args:
        category: The memory's category as it is written.
        requested: The pin the writer asked for.

    Returns:
        True for a directive; the requested pin for a fact.
    """
    return requested or is_directive(category)


def pin_at_birth(category: str | None, lasting: bool | None) -> bool:
    """The pin a memory is born with.

    Args:
        category: The memory's category.
        lasting: What was read of it: True lasting, False passing, None when nobody
            said (the person created it, or neither the judge nor the extraction did).

    Returns:
        False only for a fact read as passing; a directive is pinned whatever is passed.
    """
    return pin_for(category, lasting is not False)


def pin_after_correction(pinned: bool, lasting: bool | None) -> bool:
    """The pin a correction's successor takes: its predecessor's, or a new one.

    Never lowered: the person may have pinned the memory themselves. Raised when the
    correction of a passing fact says something lasting, or the licence would fade
    because it was written over the exam.

    Args:
        pinned: The predecessor's pin.
        lasting: What was read of the new words: True lasting, False passing, None when
            nothing was asked or decided.

    Returns:
        The pin asked for; a directive is pinned whatever it is (``pin_for``).
    """
    return pinned or lasting is True


#: What the extraction's own word for a lifetime reads as (``schemas.MemoryLifetimeType``).
_STATED_LASTING: Final[Mapping[str, bool]] = {"lasting": True, "passing": False}


def stated_lasting(lifetime: str | None) -> bool | None:
    """Read what the extraction stated of a fact as a judgement is read.

    Args:
        lifetime: ``lasting``, ``passing``, or None when it stated nothing.

    Returns:
        True lasting, False passing, None when nothing was stated.
    """
    return _STATED_LASTING.get(lifetime or "")

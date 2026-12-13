"""A memory's pin protects it from forgetting, and from nothing else (ADR-405, ADR-415).

Two kinds of automated act may take a memory out of the active set without the
person asking:

- **forgetting**: a passing fact nothing recalled for its owner's count of days fades
  (``forgetting.forget_passing_facts``), restorable while the trail keeps it;
- **maintenance**: the extraction corrects a fact (``supersede_with_update``) or
  retires one that stopped being true (``invalidate_memory``), and the daily
  consolidation merges two near-duplicates.

The pin answers the first alone. Maintenance reaches every memory, pinned or not,
whatever its category: a pinned directive is corrected, retired on an explicit
revocation, and merged like any fact. A correction keeps its predecessor's pin, and a
merge keeps a pin if either memory had one, so maintenance never reverses the pin.

The pin is decided at birth (ADR-415), and the person changes it afterwards:

- a directive (``procedural``) is always pinned: the person dictated it, it is never
  judged, and no write door leaves it unpinned (``pin_for``; the one door of the pin,
  ``management_commands.set_locked_memory_pin``, refuses to remove it);
- whatever the person creates themselves (the settings form, a creation card they
  confirm, an import that states no pin) is born pinned;
- a fact the extraction learns is born pinned unless a judgement read it as passing.
  A doubt, a failure or a switched-off judge keeps the pin: a lasting fact that fades
  is the grave error, a passing one that stays only costs room.
"""

from __future__ import annotations

from typing import Final

from src.domains.memories.models import MemoryCategory

__all__ = ["FACT_CATEGORIES", "PINNED_AT_CREATION", "is_directive", "pin_at_birth", "pin_for"]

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
        lasting: What a judgement read: True lasting, False passing, None when nothing
            judged it (the person created it, the judge is off, failed or was unsure).

    Returns:
        False only for a fact judged passing; a directive is pinned whatever is passed.
    """
    return pin_for(category, lasting is not False)

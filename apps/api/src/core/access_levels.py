"""How far a person's own device may go: the levels of an external-access key.

Dependency-free, like ``core/conversation_target.py``: the domain that issues the keys
(``domains/external_access``) and the agents that honour their level during a turn read one
vocabulary, through two predicates only, without depending on each other.

``read`` asks and reads, and is offered no tool that acts. ``standard`` acts, and every
confirmation is given in the app. ``full`` (spec 2026-11-29 §7.2) lets the acts the person may
dispense run without asking.
"""

from __future__ import annotations

from enum import StrEnum


class AccessLevel(StrEnum):
    """How far a key may go."""

    READ = "read"
    STANDARD = "standard"
    FULL = "full"


def level_allows_acts(level: AccessLevel) -> bool:
    """Whether a key of this level is offered the tools that act.

    Args:
        level: The key's level.

    Returns:
        False for ``read`` alone.
    """
    return level is not AccessLevel.READ


def level_dispenses(level: AccessLevel) -> bool:
    """Whether a key of this level lets dispensable acts run without asking.

    Args:
        level: The key's level.

    Returns:
        True for ``full`` alone.
    """
    return level is AccessLevel.FULL

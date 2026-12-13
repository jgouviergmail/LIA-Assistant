"""What a Complete external-access key answers in the person's place, act by act (ADR-420).

A ``full`` key dispenses the acts the registry declares dispensable (``acts.act_reach``), for
the turns the key starts alone — and only those this module NAMES. Every member of ``Act`` is
classified here, dispensed or kept asking with its reason: an act the registry gains is a
decision someone takes (with the owner), never a default a key inherits. An act left
unclassified asks in the app (fail closed), and the import refuses the gap so it is seen at
once (ADR-085).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.authority.acts import Act

#: The acts a Complete key answers in the person's place (spec 2026-11-29, A2). A sign-in
#: with a login the person kept (ADR-419) joined them by the owner's decision of 2026-12-11.
KEY_DISPENSED_ACTS: Final[frozenset[Act]] = frozenset(
    {
        Act.MAIL,
        Act.SMS,
        Act.CALL,
        Act.EVENT,
        Act.TASK,
        Act.CONTACT,
        Act.ROUTINE,
        Act.REMINDER,
        Act.SIGN_IN,
    }
)

#: The acts a Complete key never answers, each with the reason it keeps asking in the app.
#: None today: what the registry never dispenses (a deletion, a site's form…) asks anyway.
KEY_KEPT_ACTS: Final[Mapping[Act, str]] = {}


def assert_key_classification_complete(
    dispensed: frozenset[Act] = KEY_DISPENSED_ACTS, kept: Mapping[Act, str] = KEY_KEPT_ACTS
) -> None:
    """Refuse a registry act no decision classifies for a key.

    Args:
        dispensed: The acts a key answers.
        kept: The acts a key keeps asking for, with their reasons.

    Raises:
        AssertionError: When an act is in neither set, in both, or kept without a reason.
    """
    # Raised, never ``assert``: ``python -O`` must not silence a declaration defect.
    unclassified = set(Act) - dispensed - set(kept)
    if unclassified:
        raise AssertionError(
            f"classify {sorted(act.value for act in unclassified)} for a Complete key in "
            "agents/authority/external_keys.py: dispensed, or kept asking with its reason"
        )
    both = dispensed & set(kept)
    if both:
        raise AssertionError(f"classify {sorted(act.value for act in both)} once, not twice")
    silent = [act.value for act, reason in kept.items() if not reason.strip()]
    if silent:
        raise AssertionError(f"classify {silent} with the reason a key keeps asking")


def key_dispenses(act: Act) -> bool:
    """Whether a Complete key answers this act in the person's place.

    Args:
        act: The act a draft reaches.

    Returns:
        True only for an act this module names as dispensed.
    """
    return act in KEY_DISPENSED_ACTS


assert_key_classification_complete()

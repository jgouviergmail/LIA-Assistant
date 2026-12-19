"""A workboard card's facts carry the words of the history, never an identifier (ADR-422)."""

from __future__ import annotations

import pytest

from src.domains.feed.sources.workboard import _facts

pytestmark = pytest.mark.unit


def test_who_held_the_ticket_travels_as_presence_and_identifiers_never_do() -> None:
    facts = _facts(
        {
            "from_kind": "human",
            "from_user": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
            "to_kind": "human",
            "to_user": None,
            "run_id": "run-1",
            "predecessor_id": "a1b2",
            "notes": ["not", "a", "scalar"],
            "reason": "handed_back",
        }
    )

    assert facts == {
        "from_kind": "human",
        "from_user": True,
        "to_kind": "human",
        "to_user": False,
        "reason": "handed_back",
    }

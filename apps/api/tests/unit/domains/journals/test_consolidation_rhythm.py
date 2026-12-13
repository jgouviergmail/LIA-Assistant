"""Which change in the portrait sources is settled at the next pass, and which waits.

ADR-343 amendment 2026-12-10: a consolidation has two rhythms. What left a source, a gate
that moved and a rendering setting press; what a source only gained — a new row, a row
that changed without leaving — is background matter, paid for once in the period.
The decision is a pure reading of two source states: its table is held here, whole.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from src.domains.journals.consolidation_lifecycle import _presses

pytestmark = pytest.mark.unit


def _state() -> dict[str, Any]:
    """The state a portrait was compiled from: a plain, an aged and a related source."""
    return {
        "_rendering": {"language": "en", "with_history": True},
        "plain": {"allowed": True, "count": 3, "versions": "v1", "stamps": ["2026-06-01"]},
        "aged": {
            "allowed": True,
            "count": 4,
            "versions": "v1",
            "max_age_days": 7,
            "within_age": 2,
        },
        "nested": {
            "allowed": True,
            "count": 2,
            "versions": "v1",
            "related": {"profiles": {"count": 1, "versions": "p1"}},
        },
        "closed": {"allowed": False},
    }


def _changed(*path_and_value: Any) -> dict[str, Any]:
    """The compiled state with one value replaced, at a path of keys."""
    *path, value = path_and_value
    state = deepcopy(_state())
    node = state
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return state


@pytest.mark.parametrize(
    "current",
    [
        pytest.param(_changed("plain", "count", 2), id="a row left a source"),
        pytest.param(_changed("aged", "within_age", 1), id="a row aged out of its window"),
        pytest.param(
            _changed("nested", "related", "profiles", "count", 0), id="a related row left"
        ),
        pytest.param(_changed("plain", "allowed", False), id="a gate closed"),
        pytest.param(_changed("closed", "allowed", True), id="a gate opened"),
        pytest.param(_changed("_rendering", "language", "de"), id="a rendering setting changed"),
        pytest.param({**_state(), "added": {"allowed": True, "count": 0}}, id="a source appeared"),
        pytest.param(
            {key: value for key, value in _state().items() if key != "plain"},
            id="a source went away",
        ),
    ],
)
def test_a_change_that_must_not_wait_presses(current: dict[str, Any]) -> None:
    assert _presses(_state(), current)


@pytest.mark.parametrize(
    "current",
    [
        pytest.param(_changed("plain", "count", 4), id="a source gained a row"),
        pytest.param(_changed("aged", "within_age", 3), id="a young row was added"),
        pytest.param(
            _changed("nested", "related", "profiles", "count", 2), id="a related row was added"
        ),
        pytest.param(
            _changed("plain", "versions", "v2"), id="a row changed without leaving its source"
        ),
        pytest.param(
            _changed("nested", "related", "profiles", "versions", "p2"),
            id="a related row changed without leaving",
        ),
        pytest.param(_state(), id="nothing moved"),
    ],
)
def test_what_a_source_gained_does_not_press(current: dict[str, Any]) -> None:
    assert not _presses(_state(), current)


@pytest.mark.parametrize(
    "stored",
    [
        pytest.param(None, id="no state was kept"),
        pytest.param([], id="a state of another shape"),
        pytest.param({**_state(), "plain": True}, id="a source kept as no record"),
    ],
)
def test_a_stored_state_that_cannot_be_compared_presses(stored: Any) -> None:
    """A portrait whose provenance says nothing readable is compiled again, not kept."""
    assert _presses(stored, _state())

"""The diagnostic copy keeps what it can, cuts fairly, and says every loss where it happened."""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum, IntEnum, StrEnum
from typing import NamedTuple
from uuid import UUID

import pytest
from pydantic import JsonValue

from src.core.constants import DEBUG_OBSERVATION_EVENT_BYTES, DEBUG_OBSERVATION_PROJECTION_NODES
from src.core.debug_projection import (
    CUT_MARKER,
    OMITTED_MARKER,
    OPAQUE_MARKER,
    REDACTED_MARKER,
    SUMMARY_MARKER,
    project_observation,
)

pytestmark = pytest.mark.unit


def _encoded(value: object) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _cut(value: JsonValue, original: str) -> str:
    """A cut keeps the text's two ends and states exactly how much of its middle is gone.

    Returns:
        The kept head, so callers can compare two allowances.
    """
    assert isinstance(value, dict)
    cut = value[CUT_MARKER]
    assert isinstance(cut, dict)
    head, tail, omitted = cut["head"], cut["tail"], cut["omitted"]
    assert isinstance(head, str) and isinstance(tail, str) and isinstance(omitted, int)
    assert original.startswith(head) and original.endswith(tail)
    assert len(head) + len(tail) + omitted == len(original)
    assert omitted > 0
    return head


def _content(message: JsonValue) -> JsonValue:
    assert isinstance(message, dict)
    return message["content"]


def test_a_fact_within_budget_is_copied_whole_and_not_partial() -> None:
    value = {"prompt": "P" * 60_000, "question": "Quand ?", "count": 3, "flag": None}
    copy, partial = project_observation(value)
    assert copy == value
    assert partial is False


def test_an_oversized_input_is_cut_fairly_and_its_last_question_survives() -> None:
    history = [{"role": "human", "content": "é" * 300} for _ in range(40)]
    prompt, tool = "S" * 400_000, "R" * 120_000
    messages = [
        {"role": "system", "content": prompt},
        *history,
        {"role": "tool", "content": tool},
        {"role": "human", "content": "Quels sont mes prochains rendez-vous ?"},
    ]
    copy, partial = project_observation({"inputs": messages})
    kept = copy["inputs"]
    assert partial is True
    assert isinstance(kept, list) and len(kept) == len(messages)
    assert kept[-1] == messages[-1]
    assert kept[1:-2] == history
    system_head = _cut(_content(kept[0]), prompt)
    tool_head = _cut(_content(kept[-2]), tool)
    # Water-filling: both long texts receive the same allowance.
    assert len(system_head) == len(tool_head)
    assert _encoded(copy) <= DEBUG_OBSERVATION_EVENT_BYTES


def test_a_text_whose_size_was_estimated_is_still_cut_within_its_own_length() -> None:
    # Past the exact-measure bound a text's bytes are estimated at the ratio already seen:
    # a wide script after a long narrow text is under-estimated three times, and its cut
    # must still keep fewer characters than it has (never a head and tail that overlap).
    narrow, wide = "x" * 1_000_000, "漢" * 60_000
    copy, partial = project_observation({"narrow": narrow, "wide": wide})
    assert partial is True
    _cut(copy["narrow"], narrow)
    _cut(copy["wide"], wide)
    assert _encoded(copy) <= DEBUG_OBSERVATION_EVENT_BYTES


def test_a_long_text_cut_on_an_estimate_still_fits_the_event() -> None:
    # The wide text is beyond the allowance AND estimated at one byte a character: its
    # kept ends are measured, so the copy stays within the bound instead of tripling it.
    narrow, wide = "x" * 1_000_000, "漢" * 300_000
    copy, partial = project_observation({"narrow": narrow, "wide": wide})
    assert partial is True
    _cut(copy["narrow"], narrow)
    _cut(copy["wide"], wide)
    assert _encoded(copy) <= DEBUG_OBSERVATION_EVENT_BYTES


def test_credentials_are_always_masked_and_scripts_only_from_a_non_administrator() -> None:
    value = {"apiKey": "SECRET", "nested": {"access_token": "T"}, "code": "print(1)", "query": "x"}
    viewer, partial = project_observation(value)
    assert viewer == {
        "apiKey": {REDACTED_MARKER: "credential"},
        "nested": {"access_token": {REDACTED_MARKER: "credential"}},
        "code": {REDACTED_MARKER: "script"},
        "query": "x",
    }
    assert partial is True
    admin, _ = project_observation(value, admin=True)
    assert admin["code"] == "print(1)"
    assert "SECRET" not in json.dumps(admin) and '"T"' not in json.dumps(admin)


class _Mode(StrEnum):
    REACT = "react"


class _Level(IntEnum):
    HIGH = 3


class _Goal(Enum):
    FIND = "find_info"


class _Point(NamedTuple):
    x: int
    y: int


def test_standard_scalars_and_enumerations_read_through_their_own_base_classes() -> None:
    value = {
        "mode": _Mode.REACT,
        "level": _Level.HIGH,
        "goal": _Goal.FIND,
        "at": datetime(2026, 12, 4, 21, 0, tzinfo=UTC),
        "day": date(2026, 12, 4),
        "id": UUID(int=7),
        "price": Decimal("0.000123"),
        "huge": 2**60,
        "infinite": float("inf"),
        "point": _Point(1, 2),
        "tags": frozenset({"a"}),
    }
    copy, partial = project_observation(value)
    assert copy == {
        "mode": "react",
        "level": 3,
        "goal": "find_info",
        "at": "2026-12-04T21:00:00+00:00",
        "day": "2026-12-04",
        "id": "00000000-0000-0000-0000-000000000007",
        "price": "0.000123",
        "huge": str(2**60),
        "infinite": "inf",
        "point": {"x": 1, "y": 2},
        "tags": ["a"],
    }
    assert partial is False


def test_hostile_objects_never_run_and_are_named_opaque() -> None:
    class Hostile:
        def __repr__(self) -> str:
            raise AssertionError("never stringify an arbitrary object")

    class Text(str):
        def __str__(self) -> str:
            raise AssertionError("never call a subclass's own __str__")

    class Listing(list[int]):
        def __iter__(self) -> Iterator[int]:
            raise AssertionError("never call a subclass's own iterator")

    copy, partial = project_observation(
        {"object": Hostile(), "text": Text("kept"), "listing": Listing([1, 2])}
    )
    assert copy == {"object": {OPAQUE_MARKER: "Hostile"}, "text": "kept", "listing": [1, 2]}
    assert partial is True


def test_a_shared_value_is_copied_twice_and_only_a_real_cycle_is_marked() -> None:
    shared = {"title": "Consultation"}
    cycle: dict[str, object] = {"name": "loop"}
    cycle["self"] = cycle
    copy, _ = project_observation({"first": shared, "second": shared, "cycle": cycle})
    assert copy["first"] == copy["second"] == shared
    assert copy["cycle"] == {"name": "loop", "self": {OPAQUE_MARKER: "cycle"}}


def test_members_beyond_the_node_budget_are_counted_never_silently_dropped() -> None:
    rows = [{"id": index} for index in range(DEBUG_OBSERVATION_PROJECTION_NODES)]
    copy, partial = project_observation({"rows": rows})
    kept = copy["rows"]
    assert isinstance(kept, list) and partial is True
    marker = kept[-1]
    assert isinstance(marker, dict) and set(marker) == {OMITTED_MARKER}
    left = marker[OMITTED_MARKER]
    assert isinstance(left, int)
    assert len(kept) - 1 + left == len(rows)
    assert kept[:3] == rows[:3]


def test_an_upstream_loss_marker_makes_the_fact_partial_but_a_summary_does_not() -> None:
    _, lost = project_observation({"items": {"first": 1, OMITTED_MARKER: 4}})
    _, summarised = project_observation({"state": {SUMMARY_MARKER: {"kind": "items", "count": 9}}})
    assert lost is True
    assert summarised is False


def test_a_smaller_budget_still_keeps_short_texts_whole() -> None:
    value = {"prompt": "P" * 50_000, "answer": "Demain à 10 h."}
    copy, partial = project_observation(value, budget=8_192)
    assert partial is True
    assert copy["answer"] == "Demain à 10 h."
    _cut(copy["prompt"], value["prompt"])
    assert _encoded(copy) <= 8_192

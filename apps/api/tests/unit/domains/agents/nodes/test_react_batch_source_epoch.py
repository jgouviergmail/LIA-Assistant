"""A read never carries the batch's source revision back past an effect of that batch.

ReAct runs parallel calls under separate proof clocks seeded from the same state.
An effect advances its own clock (a new revision and cutoff); a read beside it
reports the revision it started from. The batch merge copied each call's update
« last write wins », so a read LISTED after the effect wrote the pre-effect
revision back into the state — and every proof filed before the effect matched
the state again: values read before an act became admissible as current
arguments (``registry_value_bindings``). The batch now keeps the revision and the
cutoff its latest effect left, paired, whatever the order of the calls.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.tool import ToolCall

from src.domains.agents.constants import STATE_KEY_CURRENT_TURN_ID
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes import react_execution
from src.domains.agents.semantic.proof_state import SemanticReadProof, read_proof_matches

pytestmark = pytest.mark.unit

ACCOUNT = "account-1"
BEFORE = "revision-before-the-batch"
TOOL = "fake_tool"


def _effect(call_id: str, *, revision: str, cutoff: str) -> dict[str, object]:
    return {
        "messages": [ToolMessage(content="done", tool_call_id=call_id, name=TOOL)],
        "semantic_source_valid_after": cutoff,
        "semantic_source_revision": revision,
    }


def _read(call_id: str) -> dict[str, object]:
    return {
        "messages": [ToolMessage(content="read", tool_call_id=call_id, name=TOOL)],
        "semantic_registry_proofs": {"place_a": {"usable": True}},
        "semantic_source_revision": BEFORE,
    }


def _merge(updates: list[Mapping[str, object]]) -> dict[str, object]:
    calls = [ToolCall(name=TOOL, args={}, id=f"c{index}") for index in range(len(updates))]
    state: dict[str, object] = {
        "messages": [],
        STATE_KEY_CURRENT_TURN_ID: 2,
        "semantic_source_revision": BEFORE,
    }
    request = AIMessage(content="", tool_calls=calls)
    return react_execution._merge(calls, updates, request, state)  # type: ignore[arg-type]


@pytest.mark.parametrize("order", ["effect-first", "read-first"])
def test_a_read_never_carries_the_revision_back_past_an_effect(order: str) -> None:
    effect = _effect("c0", revision="revision-after-the-act", cutoff="2026-12-04T20:10:00+00:00")
    read = _read("c1")

    result = _merge([effect, read] if order == "effect-first" else [read, effect])

    assert result["semantic_source_revision"] == "revision-after-the-act"
    assert result["semantic_source_valid_after"] == "2026-12-04T20:10:00+00:00"


@pytest.mark.parametrize("order", ["earlier-first", "later-first"])
def test_the_latest_effect_of_a_batch_names_its_revision_and_cutoff(order: str) -> None:
    earlier = _effect("c0", revision="revision-one", cutoff="2026-12-04T20:10:00+00:00")
    later = _effect("c1", revision="revision-two", cutoff="2026-12-04T20:10:00.000001+00:00")

    result = _merge([earlier, later] if order == "earlier-first" else [later, earlier])

    assert result["semantic_source_revision"] == "revision-two"
    assert result["semantic_source_valid_after"] == "2026-12-04T20:10:00.000001+00:00"


def test_a_batch_of_reads_keeps_the_revision_it_read_under() -> None:
    result = _merge([_read("c0"), _read("c1")])

    assert result["semantic_source_revision"] == BEFORE
    assert "semantic_source_valid_after" not in result


def test_a_reading_from_before_the_act_is_no_longer_current_evidence() -> None:
    """The consequence the revision exists for: an earlier proof stops matching."""
    earlier_proof = SemanticReadProof(
        revision=BEFORE,
        usable=True,
        account_id=ACCOUNT,
        source_tool=TOOL,
        observation_id="earlier-reading",
        observed_at=(datetime.now(UTC) - timedelta(seconds=5)).isoformat(),
    ).model_dump(mode="json")
    # Without the batch, that earlier reading IS current evidence: the test bites.
    assert read_proof_matches(earlier_proof, ACCOUNT, BEFORE, source_tool=TOOL)
    effect = _effect("c0", revision="revision-after-the-act", cutoff="2026-12-04T20:10:00+00:00")

    result = _merge([effect, _read("c1")])

    revision = result["semantic_source_revision"]
    assert isinstance(revision, str)
    assert not read_proof_matches(earlier_proof, ACCOUNT, revision, source_tool=TOOL)


def test_the_state_carries_the_pair_for_the_next_iteration() -> None:
    """The pair lands in the state keys the next invocation's clock is seeded from."""
    state_keys = set(MessagesState.__annotations__)
    assert {"semantic_source_revision", "semantic_source_valid_after"} <= state_keys

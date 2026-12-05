"""A reading's effect epoch is filed beside its read proof, from the same judgment.

ADR-022 amendment 2026-12-04: the merge door lets a richer reading keep its card
only within one effect epoch. The epoch is the cutoff of the last admitted effect
("origin" before any), granted to a reading whose proof is usable — never to one
that overlapped an effect, failed, or ran outside a read window.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.semantic.plan_proof_scope import (
    READ_EPOCH_ORIGIN,
    ProofWindow,
    effect_proof_scope,
    plan_proof_config,
    read_epochs,
)
from src.domains.agents.semantic.proof_state import proof_clock_from_config
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput

pytestmark = pytest.mark.unit

CUTOFF = "2026-12-04T18:02:09.123456+00:00"
COVERAGE = ["displayName", "location", "photos"]


def _window(valid_after: str | None) -> ProofWindow:
    config = plan_proof_config({"configurable": {}, "metadata": {"user_id": "account-1"}})
    clock = proof_clock_from_config(config)
    assert clock is not None
    clock["valid_after"] = valid_after
    return ProofWindow(clock, "account-1", config=config)


@pytest.mark.parametrize(
    "valid_after,expected", [(None, READ_EPOCH_ORIGIN), (CUTOFF, CUTOFF)], ids=["origin", "cutoff"]
)
def test_a_usable_proof_earns_the_epoch_an_unusable_one_none(
    valid_after: str | None, expected: str
) -> None:
    epochs = read_epochs(
        _window(valid_after),
        {"place_a": {"usable": True}, "place_b": {"usable": False}, "place_c": {}},
    )

    assert epochs == {"place_a": expected}


def _places_output(*, coverage: list[str] | None) -> UnifiedToolOutput:
    builder = ToolOutputMixin()
    builder.tool_name = "fake_places_tool"
    return builder.build_places_output(
        [{"id": "place-1", "name": "Riverside", "location": {"lat": 47.5, "lon": 6.8}}],
        query="riverside",
        coverage=coverage,
    )


async def _through_execute_tool(output: UnifiedToolOutput, *, read: bool) -> dict[str, Any]:
    """The pipeline's funnel, with the tool's own read behind the runtime's door."""

    async def _coroutine(**_: Any) -> UnifiedToolOutput:
        if not read:
            return output
        with effect_proof_scope("fake_places_tool", "read"):
            return output

    tool = SimpleNamespace(coroutine=_coroutine, args_schema=None, name="fake_places_tool")
    registry = MagicMock()
    registry.get_tool.return_value = tool
    with (
        patch.object(pe.ToolRegistry, "get_instance", return_value=registry),
        patch.object(pe, "_build_tool_runtime", side_effect=lambda t, a, c, s: dict(a)),
    ):
        projected = await pe._execute_tool(
            tool_name="fake_places_tool",
            args={},
            config={"configurable": {}, "metadata": {"run_id": "run-1", "user_id": "account-1"}},
            store=None,
            turn_id=4,
            step_id="s1",
        )
    assert projected.registry_updates is not None
    return dict(projected.registry_updates)


async def test_the_pipeline_files_a_clean_readings_epoch_beside_its_proof() -> None:
    items = await _through_execute_tool(_places_output(coverage=COVERAGE), read=True)

    (item,) = items.values()
    assert item["type"] == RegistryItemType.PLACE.value
    assert item["meta"]["coverage"] == sorted(COVERAGE)
    assert item["meta"]["read_epoch"] == READ_EPOCH_ORIGIN
    assert item["meta"]["turn_id"] == 4


async def test_a_reading_outside_a_read_window_earns_no_epoch() -> None:
    items = await _through_execute_tool(_places_output(coverage=COVERAGE), read=False)

    (item,) = items.values()
    assert item["meta"]["read_epoch"] is None


async def test_a_reading_that_declares_no_coverage_is_left_as_it_was() -> None:
    items = await _through_execute_tool(_places_output(coverage=None), read=True)

    (item,) = items.values()
    assert item["meta"]["coverage"] is None
    assert item["meta"]["read_epoch"] is None

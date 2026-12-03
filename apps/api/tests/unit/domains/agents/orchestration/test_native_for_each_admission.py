"""FOR_EACH preserves selected native values through checkpoint and real invocation."""

from copy import deepcopy

import pytest

from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from tests.unit.domains.agents.orchestration.test_native_argument_admission import (
    _Native,
)
from tests.unit.domains.agents.orchestration.test_native_argument_admission import (
    native as native,
)

pytestmark = pytest.mark.unit


def _expanded(
    native: _Native, parameters: dict[str, object], rows: list[dict[str, object]]
) -> list[ExecutionStep]:
    plan = ExecutionPlan(
        user_id="synthetic-owner",
        steps=[
            ExecutionStep(
                step_id="source",
                step_type=StepType.TOOL,
                tool_name=native.manifest.name,
                agent_name=native.manifest.agent,
            ),
            ExecutionStep(
                step_id="consume",
                step_type=StepType.TOOL,
                tool_name=native.manifest.name,
                agent_name=native.manifest.agent,
                depends_on=["source"],
                for_each="$steps.source.rows",
                parameters=parameters,
            ),
        ],
    )
    before = deepcopy(rows)
    serialized = plan.model_dump_json()
    restored = ExecutionPlan.model_validate_json(serialized)
    steps, mapping = DependencyGraph(restored).expand_for_each_steps({"source": {"rows": rows}})
    assert rows == before and plan.model_dump_json() == serialized
    return [
        ExecutionStep.model_validate_json(step.model_dump_json())
        for step in steps
        if step.step_id in mapping["consume"]
    ]


@pytest.mark.parametrize(
    "field,value",
    [
        ("label", True),
        ("label", {"private": "object"}),
        ("count", True),
        ("count", 3.7),
        ("measurement", 2**53 + 1),
        ("measurement", None),
        ("attendees", [None]),
    ],
)
async def test_invalid_selected_item_cannot_become_a_valid_native_argument(
    native: _Native,
    field: str,
    value: object,
) -> None:
    request: dict[str, object] = {"label": "nested", "count": 4, field: "$item.value"}
    steps = _expanded(native, {"label": "root", "count": 2, "request": request}, [{"value": value}])
    assert len(steps) == 1
    result = await pe._execute_tool_step(steps[0], {}, {}, 0, None)
    assert not result.success and result.error_code == "INVALID_INPUT"
    assert native.calls == []


async def test_each_item_keeps_its_actual_type_and_partial_failure(native: _Native) -> None:
    steps = _expanded(
        native,
        {
            "label": "$item.label",
            "count": 2,
            "request": {"label": "$item.label", "count": "$item.count"},
        },
        [
            {"label": "first", "count": 4, "_registry_id": "first-id"},
            {"label": "second", "count": True, "_registry_id": "second-id"},
        ],
    )
    assert steps[0].parameters["request"] == {"label": "first", "count": 4}
    assert steps[1].parameters["request"] == {"label": "second", "count": True}
    results = [await pe._execute_tool_step(step, {}, {}, 0, None) for step in steps]
    assert [result.success for result in results] == [True, False]
    assert len(native.calls) == 1 and native.calls[0][2].label == "first"


async def test_intentional_item_text_remains_text(native: _Native) -> None:
    steps = _expanded(
        native,
        {"label": "Value=$item.value", "count": 2, "request": {"label": "nested", "count": 4}},
        [{"value": True}],
    )
    result = await pe._execute_tool_step(steps[0], {}, {}, 0, None)
    assert result.success
    assert native.calls[0][0] == "Value=true"


@pytest.mark.parametrize("item", [{"value": None}, {}])
async def test_absent_or_null_list_element_is_never_an_invented_empty_address(
    native: _Native,
    item: dict[str, object],
) -> None:
    steps = _expanded(
        native,
        {
            "label": "root",
            "count": 2,
            "request": {"label": "nested", "count": 4, "attendees": ["$item.value"]},
        },
        [item],
    )
    result = await pe._execute_tool_step(steps[0], {}, {}, 0, None)
    assert not result.success and result.error_code == "INVALID_INPUT"
    assert not native.calls


def test_absent_optional_field_is_distinct_from_an_explicit_null(native: _Native) -> None:
    steps = _expanded(
        native,
        {
            "label": "root",
            "count": 2,
            "request": {"label": "nested", "count": 4, "measurement": "$item.value"},
        },
        [{}, {"value": None}],
    )
    first = steps[0].parameters["request"]
    second = steps[1].parameters["request"]
    assert isinstance(first, dict) and "measurement" not in first
    assert isinstance(second, dict) and "measurement" in second and second["measurement"] is None

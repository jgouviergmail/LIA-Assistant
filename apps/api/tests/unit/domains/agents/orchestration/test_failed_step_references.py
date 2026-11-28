"""A failed producer is a dependency failure, never a missing output field.

Production, 2026-11-20: unavailable geolocation was followed by a weather
step reading ``$steps.step_1.locations[0].locality``. The executor discarded
the producer's free-form error code and reported a reference-resolution bug.
"""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, patch

import pytest
from structlog.testing import capture_logs

from src.core.field_names import FIELD_ERROR, FIELD_ERROR_CODE, FIELD_SUCCESS
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.tools.common import ToolErrorCode

pytestmark = pytest.mark.unit

_LOCATION_FAILURE: dict[str, object] = {
    FIELD_SUCCESS: False,
    FIELD_ERROR: "Enable location sharing to use the current position.",
    FIELD_ERROR_CODE: "geolocation_unavailable",
}


def _weather_step(parameters: dict[str, object]) -> ExecutionStep:
    """Build the consumer that must stop before attempting a weather call."""
    return ExecutionStep(
        step_id="step_2",
        step_type=StepType.TOOL,
        agent_name="weather_agent",
        tool_name="get_weather_forecast_tool",
        parameters=parameters,
        depends_on=["step_1"],
    )


@pytest.mark.parametrize(
    "parameters",
    [
        {"location": "$steps.step_1.locations[0].locality", "days": 5},
        {"batch": [{"location": "$steps.step_1.locations[0].locality"}]},
        {"locations": ["$steps.step_1.locations[0].locality"]},
        {"location": "near ($steps.step_1.locations[0].locality)"},
        {"location": "near $steps.step_1.locations[0].locality"},
        {"location": "$steps.step_1.locations[0].locality,$steps.other.locations[0].locality"},
        {"location": "$steps.step_1.locations[*].locality"},
    ],
)
async def test_failed_data_reference_stops_before_the_tool(
    parameters: dict[str, object],
) -> None:
    """Every supported argument shape preserves the failed dependency's cause."""
    with capture_logs() as logs:
        result = await pe._execute_tool_step(
            step=_weather_step(parameters),
            completed_steps={"step_1": dict(_LOCATION_FAILURE)},
            config={"configurable": {}},
            wave_id=1,
            store=None,
        )

    assert result.success is False
    assert result.error_code == ToolErrorCode.DEPENDENCY_ERROR
    assert result.error is not None
    assert "step_1" in result.error
    assert "geolocation_unavailable" in result.error
    assert result.registry_updates is None
    assert not any(log["event"] == "reference_resolution_failed" for log in logs)
    assert not any(log.get("exc_info") for log in logs)
    assert not any(str(_LOCATION_FAILURE[FIELD_ERROR]) in str(log) for log in logs)


@pytest.mark.parametrize("code", ["geolocation_unavailable", "RATE_LIMITED", None])
def test_merging_a_failure_preserves_the_tools_original_code(code: str | None) -> None:
    """Non-enum tool codes must reach the response and the dependent step."""
    completed: dict[str, dict[str, object]] = {}
    pe._merge_single_step_result(
        completed,
        pe.StepResult(
            step_id="step_1",
            step_type=StepType.TOOL,
            tool_name="get_current_location_tool",
            success=False,
            error=str(_LOCATION_FAILURE[FIELD_ERROR]),
            result={**_LOCATION_FAILURE, FIELD_ERROR_CODE: code},
        ),
    )

    assert completed["step_1"] == {**_LOCATION_FAILURE, FIELD_ERROR_CODE: code}


def test_typed_failure_code_takes_precedence_over_the_raw_payload() -> None:
    """The typed executor verdict remains authoritative when it has a code."""
    completed: dict[str, dict[str, object]] = {}
    pe._merge_single_step_result(
        completed,
        pe.StepResult(
            step_id="step_1",
            step_type=StepType.TOOL,
            success=False,
            error="The provider timed out.",
            error_code=ToolErrorCode.TIMEOUT,
            result=dict(_LOCATION_FAILURE),
        ),
    )

    assert completed["step_1"][FIELD_ERROR_CODE] == "TIMEOUT"


def test_a_fallback_can_read_the_failed_steps_verdict() -> None:
    """Error handling may inspect failure fields without consuming absent data."""
    resolved = ReferenceResolver().resolve_args(
        {
            "success": "$steps.step_1.success",
            "code": "$steps.step_1.error_code",
            "error": "$steps.step_1.error",
        },
        {"step_1": dict(_LOCATION_FAILURE)},
    )

    assert resolved == {
        "success": False,
        "code": "geolocation_unavailable",
        "error": _LOCATION_FAILURE[FIELD_ERROR],
    }


def test_ordering_alone_does_not_require_success() -> None:
    """An ordering dependency without a data read may still run a fallback."""
    args, error = pe._resolve_step_references(
        _weather_step({"location": "Example City", "days": 5}),
        {"step_1": dict(_LOCATION_FAILURE)},
        context=None,
        start_time=time.time(),
        wave_id=1,
    )

    assert error is None
    assert args == {"location": "Example City", "days": 5}


@pytest.mark.parametrize("success_fields", [{}, {FIELD_SUCCESS: True}])
def test_successful_producer_still_resolves(success_fields: dict[str, object]) -> None:
    """Legacy data-only and explicit success outputs keep their normal values."""
    args, error = pe._resolve_step_references(
        _weather_step({"location": "$steps.step_1.locations[0].locality"}),
        {"step_1": {**success_fields, "locations": [{"locality": "Example City"}]}},
        context=None,
        start_time=time.time(),
        wave_id=1,
    )

    assert error is None
    assert args == {"location": "Example City"}


def test_missing_field_on_a_success_remains_a_contract_error() -> None:
    """Only declared failures change classification; a broken success stays visible."""
    with capture_logs() as logs:
        args, error = pe._resolve_step_references(
            _weather_step({"location": "$steps.step_1.locations[0].locality"}),
            {"step_1": {FIELD_SUCCESS: True}},
            context=None,
            start_time=time.time(),
            wave_id=1,
        )

    assert args is None
    assert error is not None
    assert error.error_code == ToolErrorCode.INVALID_INPUT
    assert any(log["event"] == "reference_resolution_failed" for log in logs)


async def test_failure_cascades_without_stopping_an_independent_branch() -> None:
    """Real wave scheduling propagates the cause and still evaluates a fallback."""
    weather = _weather_step({"location": "$steps.step_1.locations[0].locality"})
    plan = ExecutionPlan(
        plan_id="failed_location",
        user_id="00000000-0000-0000-0000-000000000001",
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name="place_agent",
                tool_name="get_current_location_tool",
                parameters={},
            ),
            weather,
            ExecutionStep(
                step_id="step_3",
                step_type=StepType.TOOL,
                agent_name="weather_agent",
                tool_name="get_weather_forecast_tool",
                parameters={"location": "$steps.step_2.weathers[0].location"},
                depends_on=["step_2"],
            ),
            ExecutionStep(
                step_id="fallback",
                step_type=StepType.CONDITIONAL,
                condition="$steps.step_1.success == false",
                depends_on=["step_1"],
            ),
        ],
    )
    with (
        patch(
            "src.domains.agents.context.store.get_tool_context_store",
            new=AsyncMock(return_value=None),
        ),
        patch.object(pe, "_load_execution_contexts", new=AsyncMock(return_value={})),
        capture_logs() as logs,
    ):
        result = await pe.execute_plan_parallel(
            execution_plan=plan,
            config={"configurable": {}},
            run_id="failed_location_regression",
            initial_completed_steps={"step_1": dict(_LOCATION_FAILURE)},
        )

    assert result.completed_steps["step_1"] == _LOCATION_FAILURE
    assert result.completed_steps["step_2"][FIELD_ERROR_CODE] == "DEPENDENCY_ERROR"
    assert result.completed_steps["step_3"][FIELD_ERROR_CODE] == "DEPENDENCY_ERROR"
    assert "step_1" in result.completed_steps["step_2"][FIELD_ERROR]
    assert "step_2" in result.completed_steps["step_3"][FIELD_ERROR]
    assert result.completed_steps["fallback"] == {"condition_result": True, FIELD_SUCCESS: True}
    assert not any(log["event"] == "reference_resolution_failed" for log in logs)

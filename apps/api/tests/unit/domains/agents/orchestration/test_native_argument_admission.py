"""Both real executor doors refuse malformed native input before the body runs."""

from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass
from typing import Literal
from unittest.mock import patch

import pytest
from langchain_core.tools import StructuredTool
from pydantic import AliasChoices, AliasPath, BaseModel, Field
from structlog.testing import capture_logs

from src.core.context import request_tool_manifests_ctx
from src.core.field_names import FIELD_CORRELATION_PARENT_ID
from src.core.tool_outcome import explicit_success
from src.domains.agents.effects import runtime
from src.domains.agents.nodes.react_egress_question import invoke_with_settlement
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration import unresolved_input
from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.input_requirements import REQUIRED_PARAMS_BY_TOOL
from src.domains.agents.semantic.reference_sites import selected_reference_sources
from src.domains.agents.tools import tool_registry
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper

pytestmark = pytest.mark.unit


class _Request(BaseModel):
    """A native nested request with a count and a literal string."""

    label: str = Field(description="Literal text.")
    count: int = Field(ge=0, description="Whole count.")
    numbers: list[int] = Field(default_factory=list, description="Whole quantities.")
    metrics: dict[str, int] = Field(default_factory=dict, description="Whole named quantities.")
    attendees: list[str] = Field(default_factory=list, description="Actual retrieved addresses.")
    measurement: float = Field(default=0.0, description="Numeric value without silent rounding.")
    amount: int = Field(
        default=0,
        validation_alias=AliasChoices("amount", AliasPath("page", "size")),
        description="Aliased whole amount.",
    )


@dataclass
class _Native:
    manifest: ToolManifest
    tool: StructuredTool
    calls: list[tuple[str, int, _Request]]


@pytest.fixture
def native(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Native]:
    manifest = ToolManifest(
        name="get_native_contract_probe_tool",
        agent="probe_agent",
        description="Read a bounded synthetic payload.",
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
        parameters=[
            ParameterSchema("label", "string", True, "Literal text."),
            ParameterSchema("count", "integer", True, "Whole count."),
            ParameterSchema(
                "request", "object", True, "Nested payload.", schema=_Request.model_json_schema()
            ),
        ],
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    monkeypatch.setattr(pe.ToolRegistry, "_instance", None)
    runtime.reset_policy_cache()
    calls: list[tuple[str, int, _Request]] = []

    async def body(label: str, count: int, request: _Request) -> dict[str, object]:
        calls.append((label, count, request))
        return {"success": True}

    tool = StructuredTool.from_function(
        coroutine=body, name=manifest.name, description=manifest.description
    )
    tool_registry.register_external_tool(tool)
    token = request_tool_manifests_ctx.set([manifest])
    try:
        yield _Native(manifest, tool, calls)
    finally:
        request_tool_manifests_ctx.reset(token)
        runtime.reset_policy_cache()


async def _invoke(
    native: _Native,
    mode: str,
    arguments: dict[str, object],
    completed_steps: dict[str, dict[str, object]] | None = None,
) -> object:
    if mode == "react":
        return await invoke_with_settlement(
            ReactToolWrapper(native.tool),
            arguments,
            timeout=5,
            state={},
            tool_name=native.manifest.name,
        )
    step = ExecutionStep(
        step_id="read",
        step_type=StepType.TOOL,
        tool_name=native.manifest.name,
        agent_name=native.manifest.agent,
        parameters=arguments,
    )
    result = await pe._execute_tool_step(step, completed_steps or {}, {}, 0, None)
    return result.result if result.result is not None else result.model_dump()


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize(
    ("field", "value"),
    [("label", {"private": "not literal text"}), ("label", True), ("count", True), ("count", 3.7)],
)
async def test_bad_shapes_never_reach_a_native_body(
    native: _Native,
    mode: str,
    nested: bool,
    field: Literal["label", "count"],
    value: object,
) -> None:
    child: dict[str, object] = {"label": "unchanged", "count": 4}
    arguments: dict[str, object] = {"label": "root", "count": 2, "request": child}
    (child if nested else arguments)[field] = value
    result = await _invoke(native, mode, arguments)
    assert not explicit_success(result)
    assert native.calls == []
    code = (
        result.get("error_code")
        if isinstance(result, dict)
        else getattr(result, "error_code", None)
    )
    assert code == "INVALID_INPUT"


@pytest.mark.parametrize("mode", ["pipeline", "react"])
async def test_valid_values_reach_the_same_typed_native_body(native: _Native, mode: str) -> None:
    result = await _invoke(
        native, mode, {"label": "root", "count": 2, "request": {"label": "nested", "count": 4}}
    )
    assert explicit_success(result)
    assert native.calls == [("root", 2, _Request(label="nested", count=4))]


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize("field,value", [("numbers", [True]), ("metrics", {"count": True})])
async def test_container_numbers_cannot_be_fabricated_from_booleans(
    native: _Native,
    mode: str,
    field: str,
    value: object,
) -> None:
    result = await _invoke(
        native,
        mode,
        {"label": "root", "count": 2, "request": {"label": "nested", "count": 4, field: value}},
    )
    assert not explicit_success(result)
    assert not native.calls


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize("value", [None, "retrieved@example.test"])
async def test_nullable_retrieved_address_must_be_present_before_singleton_invocation(
    native: _Native,
    mode: str,
    value: str | None,
) -> None:
    resolved = ReferenceResolver().resolve_args(
        {
            "label": "root",
            "count": 2,
            "request": {
                "label": "nested",
                "count": 4,
                "attendees": ["$steps.mail.emails[1].from_email"],
            },
        },
        {"mail": {"emails": [{"from_email": "first@example.test"}, {"from_email": value}]}},
    )
    result = await _invoke(native, mode, resolved)
    assert explicit_success(result) is (value is not None)
    if value is None:
        assert not native.calls
    else:
        assert native.calls[0][2].attendees == [value]


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize("value", [True, "2"])
async def test_nested_native_alias_keeps_safe_conversion_but_not_bool(
    native: _Native,
    mode: str,
    value: object,
) -> None:
    result = await _invoke(
        native,
        mode,
        {
            "label": "root",
            "count": 2,
            "request": {"label": "nested", "count": 4, "page": {"size": value}},
        },
    )
    assert explicit_success(result) is (value == "2")
    if value == "2":
        assert native.calls[0][2].amount == 2
    else:
        assert native.calls == []


async def test_pipeline_system_correlation_never_becomes_a_native_argument(native: _Native) -> None:
    result = await _invoke(
        native,
        "pipeline",
        {
            "label": "root",
            "count": 2,
            "request": {"label": "nested", "count": 4},
            FIELD_CORRELATION_PARENT_ID: "parent-source",
        },
    )
    assert explicit_success(result)
    assert len(native.calls) == 1


def test_missing_reference_refusal_and_logs_withhold_the_private_payload() -> None:
    secret = "PRIVATE_REFERENCE_PAYLOAD"
    step = ExecutionStep(
        step_id="missing",
        step_type=StepType.TOOL,
        tool_name="get_native_contract_probe_tool",
        agent_name="probe_agent",
        parameters={"request": {"label": secret, "count": "$steps.private.missing"}},
    )
    # The refusal is logged by the one answer to an unresolved input (``unresolved_input``).
    with patch.object(unresolved_input.logger, "error") as logged:
        arguments, result = pe._resolve_step_references(step, {}, None, 0, 0)
    assert arguments is None and result is not None and not result.success
    assert result.error_code == "INVALID_INPUT"
    assert secret not in str(result.error)
    assert "$steps.private" not in str(result.error)
    assert logged.call_args is not None
    assert secret not in str(logged.call_args)
    assert "args" not in logged.call_args.kwargs
    assert "error" not in logged.call_args.kwargs


@pytest.mark.parametrize("value", [True, None, {"private": "object"}, "valid label"])
@pytest.mark.parametrize("syntax", ["reference", "jinja"])
async def test_plain_source_reference_keeps_its_value_kind_before_native_admission(
    native: _Native,
    value: object,
    syntax: str,
) -> None:
    reference = (
        "$steps.source.rows[1].label"
        if syntax == "reference"
        else "{{ steps.source.rows[1].label }}"
    )
    result = await _invoke(
        native,
        "pipeline",
        {
            "label": reference,
            "count": 2,
            "request": {"label": "nested", "count": 4},
        },
        {"source": {"rows": [{"label": "first"}, {"label": value}]}},
    )
    assert explicit_success(result) is isinstance(value, str)
    if isinstance(value, str):
        assert native.calls[0][0] == value
    else:
        assert native.calls == []


async def test_intentional_text_template_stays_text_without_a_false_source_proof(
    native: _Native,
) -> None:
    arguments: dict[str, object] = {
        "label": "Read {{ steps.source.rows[1].label | upper }} next",
        "count": 2,
        "request": {"label": "nested", "count": 4},
    }
    steps: dict[str, dict[str, object]] = {
        "source": {
            "rows": [
                {"label": "first", "_registry_id": "first"},
                {"label": "second", "_registry_id": "second"},
            ]
        }
    }
    assert selected_reference_sources(arguments, steps, {}) == {}
    result = await _invoke(native, "pipeline", arguments, steps)
    assert explicit_success(result)
    assert native.calls[0][0] == "Read SECOND next"


@pytest.mark.parametrize(
    "expression",
    [
        "steps.source.matrix[0][0]",
        "steps.source.rows[1]['label']",
        "steps['source']['rows'][1]['label']",
    ],
)
@pytest.mark.parametrize("value", [True, None, {"private": "object"}, "valid label"])
async def test_pure_jinja_lookup_never_renders_a_source_as_text(
    native: _Native,
    expression: str,
    value: object,
) -> None:
    result = await _invoke(
        native,
        "pipeline",
        {
            "label": "{{ " + expression + " }}",
            "count": 2,
            "request": {"label": "nested", "count": 4},
        },
        {"source": {"matrix": [[value]], "rows": [{"label": "first"}, {"label": value}]}},
    )
    assert explicit_success(result) is isinstance(value, str)
    assert len(native.calls) == int(isinstance(value, str))
    if isinstance(value, str):
        assert native.calls[0][0] == value


async def test_unrepresentable_pure_lookup_is_refused_before_rendering(native: _Native) -> None:
    result = await _invoke(
        native,
        "pipeline",
        {
            "label": "{{ steps.source['private.label'] }}",
            "count": 2,
            "request": {"label": "nested", "count": 4},
        },
        {"source": {"private.label": True}},
    )
    assert not explicit_success(result)
    assert isinstance(result, dict) and result["error_code"] == "INVALID_INPUT"
    assert not native.calls


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize("value", [42, 2**53, 2**53 + 1])
async def test_numeric_admission_never_loses_an_integer_in_a_float(
    native: _Native,
    mode: str,
    value: int,
) -> None:
    result = await _invoke(
        native,
        mode,
        {
            "label": "root",
            "count": 2,
            "request": {"label": "nested", "count": 4, "measurement": value},
        },
    )
    exact = value == float(value)
    assert explicit_success(result) is exact
    assert bool(native.calls) is exact
    if exact:
        assert native.calls[0][2].measurement == value


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize("nested", [False, True])
async def test_validation_diagnostics_never_publish_dynamic_input_keys(
    native: _Native,
    mode: str,
    nested: bool,
) -> None:
    private_key = "PRIVATE_PERSON_EMAIL@example.test"
    request: dict[str, object] = {"label": "nested", "count": 4}
    arguments: dict[str, object] = {"label": "root", "count": 2, "request": request}
    if nested:
        request["metrics"] = {private_key: "PRIVATE_INVALID_VALUE"}
    else:
        arguments[private_key] = "PRIVATE_INVALID_VALUE"
    with capture_logs() as logs:
        result = await _invoke(native, mode, arguments)
    # Only the Pipeline drops an invented top-level key; a wrong value stays refused.
    dropped = mode == "pipeline" and not nested
    assert explicit_success(result) is dropped
    assert len(native.calls) == int(dropped)
    for published in (str(result), str(logs)):
        assert private_key not in published
        assert "PRIVATE_INVALID_VALUE" not in published


_INVENTED = {
    "label": "root",
    "count": 2,
    "request": {"label": "nested", "count": 4, "order": "desc"},
    "order_by": "date",
}


async def test_pipeline_drops_invented_options_and_runs_the_declared_call(
    native: _Native,
) -> None:
    """A planner option the tool never declared is removed and said, as before the lot."""
    with capture_logs() as logs:
        result = await _invoke(native, "pipeline", deepcopy(_INVENTED))
    assert explicit_success(result)
    assert native.calls == [("root", 2, _Request(label="nested", count=4))]
    stripped = [entry for entry in logs if entry["event"] == "tool_hallucinated_params_stripped"]
    assert [entry["stripped_params"] for entry in stripped] == [["order_by", "request.order"]]
    assert stripped[0]["tool_name"] == native.manifest.name


async def test_react_still_refuses_an_invented_option_its_model_can_correct(
    native: _Native,
) -> None:
    result = await _invoke(native, "react", deepcopy(_INVENTED))
    assert not explicit_success(result)
    assert native.calls == []


async def test_an_empty_required_value_is_refused_without_logging_the_other_arguments(
    native: _Native, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(REQUIRED_PARAMS_BY_TOOL, native.manifest.name, ["label"])
    secret = "PRIVATE_NOTE_ABOUT_A_PERSON"
    arguments: dict[str, object] = {
        "label": " ",
        "count": 2,
        "request": {"label": secret, "count": 4},
    }
    with capture_logs() as logs:
        result = await _invoke(native, "pipeline", arguments)
    assert not explicit_success(result)
    assert native.calls == []
    assert secret not in str(logs)


async def test_a_failing_body_is_said_without_its_exception_text(native: _Native) -> None:
    secret = "PRIVATE_PROVIDER_ANSWER"

    async def failing(label: str, count: int, request: _Request) -> dict[str, object]:
        raise ValueError(secret)

    native.tool.coroutine = failing
    with capture_logs() as logs:
        result = await _invoke(
            native, "pipeline", {"label": "root", "count": 2, "request": {"label": "n", "count": 4}}
        )
    assert not explicit_success(result)
    assert isinstance(result, dict) and result["error_code"] == "INTERNAL_ERROR"
    assert secret not in str(result)
    assert secret not in str(logs)


@pytest.mark.parametrize("field,value", [("count", True), ("label", {"private": "text"})])
async def test_pipeline_never_drops_an_invented_option_beside_a_wrong_value(
    native: _Native, field: str, value: object
) -> None:
    arguments = deepcopy(_INVENTED)
    arguments[field] = value
    result = await _invoke(native, "pipeline", arguments)
    assert not explicit_success(result)
    assert native.calls == []

"""A planner proposes an unfilled leaf without changing a chosen item or its siblings."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace

import pytest

from src.core.config import settings
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.registry.catalogue import OutputFieldSchema, ParameterSchema, ToolManifest
from src.domains.agents.semantic.expansion_service import (
    generate_jinja2_suggestions,
    generate_linking_hints_for_plan,
)
from src.domains.agents.semantic.planner_links import dependencies_with_plan_sources
from src.domains.agents.sms.catalogue_manifests import SMS_TOOL_MANIFESTS

pytestmark = pytest.mark.unit


def _sms_contract(name: str) -> ToolManifest:
    return next(manifest for manifest in SMS_TOOL_MANIFESTS if manifest.name == name)


@contextmanager
def _offered(*manifests: ToolManifest) -> Iterator[None]:
    token = request_tool_manifests_ctx.set(list(manifests))
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _steps(request: dict[str, object]) -> list[dict[str, object]]:
    return [
        {"step_id": "search", "tool_name": "search_sms_tool", "parameters": {}},
        {"step_id": "read", "tool_name": "get_sms_tool", "parameters": {"request": request}},
    ]


def test_a_real_sms_contract_offers_its_message_id_leaf() -> None:
    with _offered(_sms_contract("search_sms_tool"), _sms_contract("get_sms_tool")):
        actual = generate_jinja2_suggestions(
            "get_sms_tool",
            "request.message_id",
            ["search"],
            step_tool_mapping={"search": "search_sms_tool"},
        )
    assert actual == ["$steps.search.sms_messages[0].id"]


def test_missing_nested_identity_keeps_its_body_offset_and_all_other_arguments() -> None:
    steps = _steps({"body_offset": 17})
    original = deepcopy(steps)
    with _offered(_sms_contract("search_sms_tool"), _sms_contract("get_sms_tool")):
        actual = generate_linking_hints_for_plan(steps)
    assert actual == {"read.request.message_id": ["$steps.search.sms_messages[0].id"]}
    assert steps == original


@pytest.mark.parametrize("value", ["$steps.search.sms_messages[1].id", None, "", False])
def test_a_supplied_leaf_is_never_replaced_by_the_first_sample(value: object) -> None:
    steps = _steps({"message_id": value, "body_offset": 17})
    original = deepcopy(steps)
    with _offered(_sms_contract("search_sms_tool"), _sms_contract("get_sms_tool")):
        assert generate_linking_hints_for_plan(steps) == {}
    assert steps == original


def test_replanning_keeps_the_explicit_second_sms_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "semantic_linking_enabled", True)
    plan = ExecutionPlan(
        user_id="owner",
        steps=[
            ExecutionStep(
                step_id="search",
                step_type=StepType.TOOL,
                tool_name="search_sms_tool",
                agent_name="sms_agent",
            ),
            ExecutionStep(
                step_id="read",
                step_type=StepType.TOOL,
                tool_name="get_sms_tool",
                agent_name="sms_agent",
                depends_on=["search"],
                parameters={
                    "request": {"message_id": "$steps.search.sms_messages[1].id", "body_offset": 17}
                },
            ),
        ],
    )
    original = plan.model_dump()
    with _offered(_sms_contract("search_sms_tool"), _sms_contract("get_sms_tool")):
        assert dependencies_with_plan_sources("existing context", plan) == "existing context"
    assert plan.model_dump() == original


def _variant_consumer() -> ToolManifest:
    branches: list[dict[str, object]] = []
    for kind, identity in (("sms", "sms_message_id"), ("mail", "message_id")):
        branches.append(
            {
                "type": "object",
                "properties": {
                    "kind": {"const": kind, "type": "string"},
                    "message_id": {"type": "string", "x-semantic-type": identity},
                },
                "required": ["kind", "message_id"],
            }
        )
    return replace(
        _sms_contract("get_sms_tool"),
        parameters=[
            ParameterSchema("request", "object", True, "Selection", schema={"oneOf": branches})
        ],
    )


@pytest.mark.parametrize("kind", ["sms", "mail", None])
def test_a_branch_cannot_borrow_the_other_branch_identity(kind: str | None) -> None:
    selection: dict[str, object] = {} if kind is None else {"kind": kind}
    with _offered(_sms_contract("search_sms_tool"), _variant_consumer()):
        actual = generate_linking_hints_for_plan(_steps(selection))
    expected = (
        {"read.request.message_id": ["$steps.search.sms_messages[0].id"]} if kind == "sms" else {}
    )
    assert actual == expected


def test_a_whole_request_is_never_replaced_with_an_identity_scalar() -> None:
    with _offered(_sms_contract("search_sms_tool"), _sms_contract("get_sms_tool")):
        assert not generate_jinja2_suggestions(
            "get_sms_tool", "request", ["search"], step_tool_mapping={"search": "search_sms_tool"}
        )


@pytest.mark.parametrize("limit", [0, -1])
def test_a_closed_suggestion_budget_publishes_no_reference(limit: int) -> None:
    target = replace(
        _sms_contract("get_sms_tool"),
        parameters=[ParameterSchema("id", "string", True, "ID", semantic_type="sms_message_id")],
    )
    with _offered(_sms_contract("search_sms_tool"), target):
        assert not generate_jinja2_suggestions(
            target.name, "id", ["search"], limit, step_tool_mapping={"search": "search_sms_tool"}
        )


def test_an_ambiguous_step_name_does_not_choose_an_arbitrary_source_tool() -> None:
    source = _sms_contract("search_sms_tool")
    other = replace(
        source,
        name="search_sms_archived_tool",
        outputs=[
            OutputFieldSchema("archived[].id", "string", "ID", semantic_type="sms_message_id")
        ],
    )
    target = replace(
        _sms_contract("get_sms_tool"),
        parameters=[ParameterSchema("id", "string", True, "ID", semantic_type="sms_message_id")],
    )
    with _offered(source, other, target):
        assert generate_jinja2_suggestions(target.name, "id", ["search_sms"]) == []


def test_list_items_keep_their_positions_and_independent_selections() -> None:
    target = replace(
        _sms_contract("get_sms_tool"),
        parameters=[
            ParameterSchema(
                "request",
                "array",
                True,
                "Selections",
                schema={
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "message_id": {"type": "string", "x-semantic-type": "sms_message_id"},
                            "body_offset": {"type": "integer"},
                        },
                    },
                },
            )
        ],
    )
    steps: list[dict[str, object]] = [
        {"step_id": "search", "tool_name": "search_sms_tool", "parameters": {}},
        {
            "step_id": "read",
            "tool_name": target.name,
            "parameters": {
                "request": [
                    {"body_offset": 17},
                    {"message_id": "$steps.search.sms_messages[1].id", "body_offset": 23},
                ]
            },
        },
    ]
    original = deepcopy(steps)
    with _offered(_sms_contract("search_sms_tool"), target):
        assert generate_linking_hints_for_plan(steps) == {
            "read.request[0].message_id": ["$steps.search.sms_messages[0].id"]
        }
    assert steps == original


def test_a_declared_unavailable_source_never_falls_back_to_a_name_match() -> None:
    target = replace(
        _sms_contract("get_sms_tool"),
        parameters=[ParameterSchema("id", "string", True, "ID", semantic_type="sms_message_id")],
    )
    with _offered(_sms_contract("search_sms_tool"), target):
        assert (
            generate_jinja2_suggestions(
                target.name,
                "id",
                ["search_sms"],
                step_tool_mapping={"search_sms": "withdrawn_tool"},
            )
            == []
        )


@pytest.mark.parametrize("parent", [None, False, "provided request"])
def test_a_supplied_scalar_parent_is_not_silently_rebuilt(parent: object) -> None:
    steps: list[dict[str, object]] = [
        {"step_id": "search", "tool_name": "search_sms_tool"},
        {"step_id": "read", "tool_name": "get_sms_tool", "parameters": {"request": parent}},
    ]
    with _offered(_sms_contract("search_sms_tool"), _sms_contract("get_sms_tool")):
        assert generate_linking_hints_for_plan(steps) == {}


def test_non_identifier_keys_cannot_hide_an_explicit_selection() -> None:
    target = replace(
        _sms_contract("get_sms_tool"),
        parameters=[
            ParameterSchema(
                "request",
                "object",
                True,
                "Selection",
                schema={
                    "type": "object",
                    "properties": {
                        "message-id": {"type": "string", "x-semantic-type": "sms_message_id"}
                    },
                },
            )
        ],
    )
    with _offered(_sms_contract("search_sms_tool"), target):
        assert (
            generate_linking_hints_for_plan(
                _steps({"message-id": "$steps.search.sms_messages[1].id"})
            )
            == {}
        )
        assert generate_linking_hints_for_plan(_steps({})) == {
            'read.request["message-id"]': ["$steps.search.sms_messages[0].id"]
        }


def test_nested_hints_share_the_configured_argument_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "semantic_linking_enabled", True)
    monkeypatch.setattr(settings, "semantic_linking_max_suggestions", 2)
    target = replace(
        _sms_contract("get_sms_tool"),
        parameters=[
            ParameterSchema(
                "request",
                "object",
                True,
                "Selections",
                schema={
                    "type": "object",
                    "properties": {
                        key: {"type": "string", "x-semantic-type": "sms_message_id"}
                        for key in ("first", "second", "third")
                    },
                },
            )
        ],
    )
    plan = ExecutionPlan(
        user_id="owner",
        steps=[
            ExecutionStep(
                step_id="search",
                step_type=StepType.TOOL,
                tool_name="search_sms_tool",
                agent_name="sms_agent",
            ),
            ExecutionStep(
                step_id="read",
                step_type=StepType.TOOL,
                tool_name="get_sms_tool",
                agent_name="sms_agent",
            ),
        ],
    )
    with _offered(_sms_contract("search_sms_tool"), target):
        hints = json.loads(dependencies_with_plan_sources("", plan))["plan_parameter_sources"]
    assert hints == {
        "read.request.first": ["$steps.search.sms_messages[0].id"],
        "read.request.second": ["$steps.search.sms_messages[0].id"],
    }

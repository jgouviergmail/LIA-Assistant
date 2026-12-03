"""Unknown MCP effects never grant read trust or manufacture a known write."""

from collections.abc import Iterator
from dataclasses import replace
from typing import Literal

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.effects.gate import GateAction, decide_effect
from src.domains.agents.effects.preapproval import preapproved_scope
from src.domains.agents.effects.scope import EffectScope
from src.domains.agents.orchestration.plan_predicates import (
    plan_contains_mutation,
    plan_writes_without_write_intent,
)
from src.domains.agents.registry.catalogue import (
    ToolManifest,
    is_initiative_eligible,
    is_read_only_tool,
)
from src.domains.agents.registry.confirmation_rule import requires_confirmation
from src.domains.agents.registry.tool_read_policy import is_pure_read_tool
from src.domains.agents.services.outcome_evidence import observe_requested_outcome
from src.infrastructure.mcp.confirmation import (
    ServerToolConfirmations,
    StoredToolChoice,
    ToolChoice,
    declaration_fingerprint,
    resolve_server_confirmation,
    resolve_tool_confirmation,
)
from src.infrastructure.mcp.registration import build_mcp_tool_manifest

pytestmark = pytest.mark.unit


@pytest.fixture(params=["get_balance", "cancel_subscription", "send_notice", "mcp_demo_lookup"])
def tool_name(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture(params=["admin", "user", None])
def origin(request: pytest.FixtureRequest) -> Literal["admin", "user"] | None:
    if request.param is None:
        return None
    return "admin" if request.param == "admin" else "user"


@pytest.fixture(params=[None, {}, {"read_only_hint": True}])
def manifest(
    request: pytest.FixtureRequest, tool_name: str, origin: Literal["admin", "user"] | None
) -> Iterator[ToolManifest]:
    tool = build_mcp_tool_manifest(
        adapter_name=tool_name,
        agent_name="mcp_demo_agent",
        tool_name=tool_name,
        description="Server operation.",
        input_schema={"type": "object"},
        semantic_keywords=[],
        hitl_required=False,
        annotations=request.param,
        mcp_origin=origin,
        mcp_server_key="demo",
    )
    token = request_tool_manifests_ctx.set([tool])
    try:
        yield tool
    finally:
        request_tool_manifests_ctx.reset(token)


@pytest.mark.parametrize(
    "server,account,instance,permitted",
    [
        (False, None, True, True),
        (None, False, True, True),
        (True, False, False, False),
        (None, None, True, False),
        (None, None, False, True),
    ],
)
@pytest.mark.parametrize(
    "annotations", [{"read_only_hint": True}, {"read_only_hint": False, "destructive_hint": False}]
)
def test_explicit_follow_declarations_is_preserved_but_defaults_grant_nothing(
    monkeypatch: pytest.MonkeyPatch,
    server: bool | None,
    account: bool | None,
    instance: bool,
    permitted: bool,
    annotations: dict[str, bool],
) -> None:
    from src.core.config import settings

    monkeypatch.setattr(settings, "mcp_hitl_required", instance)
    resolved = resolve_server_confirmation(server, account)
    choices = ServerToolConfirmations(
        resolved.always, {}, resolved.authorizes_declared_non_destructive
    )
    own = choices.for_tool({"name": "lookup", "annotations": annotations})
    assert own.standing_approval is permitted
    manifest = build_mcp_tool_manifest(
        adapter_name="lookup_alias",
        agent_name="mcp_demo_agent",
        tool_name="lookup",
        description="Server operation.",
        input_schema={"type": "object"},
        semantic_keywords=[],
        hitl_required=own.hitl_required,
        annotations=annotations,
        mcp_origin="user",
        standing_approval=own.standing_approval,
    )
    assert requires_confirmation(manifest) is not permitted
    assert not is_read_only_tool(manifest)
    assert not is_initiative_eligible(manifest)
    assert not choices.for_tool({"name": "opaque"}).standing_approval
    assert not choices.for_tool(
        {"name": "get_balance", "annotations": {"destructive_hint": True}}
    ).standing_approval


def test_unknown_is_guarded_without_claiming_an_intent_violation(manifest: ToolManifest) -> None:
    plan = {"steps": [{"tool_name": manifest.name}]}
    assert plan_contains_mutation(plan)
    assert plan_writes_without_write_intent(plan, {"is_mutation_intent": False}) == []
    assert not is_read_only_tool(manifest)
    assert not is_pure_read_tool(manifest)
    assert not is_initiative_eligible(manifest)
    assert not is_initiative_eligible(replace(manifest, initiative_eligible=True))
    assert requires_confirmation(manifest)
    assert decide_effect(manifest.mutation_policy, None).action is GateAction.REFUSE


def test_unknown_operation_is_not_invented_from_an_alias(manifest: ToolManifest) -> None:
    evidence = observe_requested_outcome(manifest.name, {}, {"success": True, "data": {"id": "x"}})
    assert evidence is not None
    assert evidence["kind"] == "unknown"
    assert evidence["operation"] is None


@pytest.mark.parametrize(
    "annotations",
    [None, {"read_only_hint": True}, {"read_only_hint": False, "destructive_hint": False}],
)
def test_valid_never_remains_an_approval_not_read_trust(
    annotations: dict[str, bool] | None,
) -> None:
    input_schema: dict[str, object] = {"type": "object"}
    declaration = {"annotations": annotations, "input_schema": input_schema}
    stored = StoredToolChoice(ToolChoice.NEVER, declaration_fingerprint(declaration))
    own = resolve_tool_confirmation(True, stored, declaration)
    manifest = build_mcp_tool_manifest(
        adapter_name="lookup_alias",
        agent_name="mcp_demo_agent",
        tool_name="lookup",
        description="Server operation.",
        input_schema=input_schema,
        semantic_keywords=[],
        hitl_required=own.hitl_required,
        annotations=annotations,
        mcp_origin="user",
        mcp_server_key="demo",
        standing_approval=own.standing_approval,
    )
    token = request_tool_manifests_ctx.set([manifest])
    try:
        assert not requires_confirmation(manifest)
        scope = preapproved_scope(
            manifest.name, manifest.mutation_policy, EffectScope("run", "call")
        )
        assert scope is not None and scope.approved
        assert scope.approval_kind == "standing_choice"
        assert decide_effect(manifest.mutation_policy, scope).action is GateAction.LEDGER
        assert not is_read_only_tool(manifest)
        assert not is_initiative_eligible(manifest)
    finally:
        request_tool_manifests_ctx.reset(token)


def test_unknown_effect_cannot_be_an_automatic_verifier(manifest: ToolManifest) -> None:
    from src.domains.agents.services.efficacy_runtime import has_available_verifier

    assert not has_available_verifier([manifest.name], "pipeline", ["mcp_demo"])


def test_new_installation_asks_but_configured_operator_permission_survives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.config.mcp import MCPSettings

    monkeypatch.delenv("MCP_HITL_REQUIRED", raising=False)
    assert MCPSettings(_env_file=None).mcp_hitl_required is True
    monkeypatch.setenv("MCP_HITL_REQUIRED", "false")
    assert MCPSettings(_env_file=None).mcp_hitl_required is False


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("write_intent", [False, True])
def test_unknown_effect_keeps_semantic_risk_review_without_inventing_intent_mismatch(
    manifest: ToolManifest, batch: bool, write_intent: bool
) -> None:
    from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
    from src.domains.agents.orchestration.semantic_validator import (
        should_trigger_semantic_validation,
    )

    steps = [
        ExecutionStep(
            step_id="step_1",
            step_type=StepType.TOOL,
            agent_name=manifest.agent,
            tool_name=manifest.name,
            parameters={},
        )
    ]
    if batch:
        steps.append(
            ExecutionStep(
                step_id="step_2",
                step_type=StepType.TOOL,
                agent_name=manifest.agent,
                tool_name=manifest.name,
                parameters={"items": "$steps.step_1.results[*]"},
            )
        )
    plan = ExecutionPlan(plan_id="plan", user_id="owner", session_id="session", steps=steps)
    assert should_trigger_semantic_validation(
        plan, "Run the requested operation", query_intelligence={"is_mutation_intent": write_intent}
    ) == (True, "unknown_tool_effect")

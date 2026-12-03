"""Native admission must preserve established MCP adapters and wire conversions."""

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.effects import runtime as gate_runtime
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.tools import tool_registry
from src.infrastructure.mcp.confirmation import (
    StoredToolChoice,
    ToolChoice,
    declaration_fingerprint,
    resolve_tool_confirmation,
)
from src.infrastructure.mcp.registration import build_mcp_tool_manifest
from src.infrastructure.mcp.tool_adapter import MCPToolAdapter
from tests.helpers.mcp_access import installed_shared_mcp_access
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "reference,source,expected",
    [
        ("$steps.source.value", {"k": 1}, '{"k": 1}'),
        ("{{ steps.source.value }}", {"k": 1}, "{&#39;k&#39;: 1}"),
        ("$item.value", True, "true"),
        ("$item.value", 2**53 + 1, str(2**53 + 1)),
    ],
)
async def test_real_mcp_pipeline_retains_its_previous_wire_values(
    monkeypatch: pytest.MonkeyPatch,
    reference: str,
    source: object,
    expected: str,
) -> None:
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"data": {"type": "string"}, "count": {"type": "integer"}},
        "required": ["data", "count"],
    }
    adapter = MCPToolAdapter.from_mcp_tool("fixture", "read", "Read synthetic values.", schema)
    declaration = {"annotations": {"read_only_hint": True}, "input_schema": schema}
    approval = resolve_tool_confirmation(
        True, StoredToolChoice(ToolChoice.NEVER, declaration_fingerprint(declaration)), declaration
    )
    ledger = AsyncMock()
    ledger.claim.return_value = gate_runtime.ClaimTicket(
        effect_id=uuid4(), claim_token=uuid4(), served_result=None
    )
    monkeypatch.setattr(gate_runtime, "_LEDGER", ledger)
    manifest = build_mcp_tool_manifest(
        adapter.name,
        "mcp_fixture_agent",
        "read",
        adapter.description,
        schema,
        [],
        approval.hitl_required,
        annotations={"read_only_hint": True},
        standing_approval=approval.standing_approval,
        mcp_origin="admin",
        mcp_server_key="fixture",
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    monkeypatch.setattr(pe.ToolRegistry, "_instance", None)
    tool_registry.register_external_tool(adapter)
    received: list[dict[str, object]] = []

    async def answer(_server: str, _tool: str, arguments: dict[str, object]) -> str:
        received.append(arguments)
        return '{"result":"received"}'

    manager = AsyncMock()
    manager.call_tool.side_effect = answer
    token = request_tool_manifests_ctx.set([manifest])
    try:
        with (
            installed_shared_mcp_access() as actor,
            installed_runtime_context(user_id=actor.id),
            treatment_collector(run_id="mcp-input-compatibility"),
            patch(
                "src.infrastructure.mcp.client_manager.get_mcp_client_manager", return_value=manager
            ),
        ):
            step = ExecutionStep(
                step_id="read",
                step_type=StepType.TOOL,
                tool_name=adapter.name,
                agent_name=manifest.agent,
                parameters={"data": reference, "count": 3.7},
            )
            if reference.startswith("$item"):
                step.for_each = "$steps.source.rows"
                plan = ExecutionPlan(
                    user_id=str(actor.id),
                    steps=[
                        ExecutionStep(
                            step_id="source",
                            step_type=StepType.TOOL,
                            tool_name=adapter.name,
                            agent_name=manifest.agent,
                        ),
                        step,
                    ],
                )
                steps, mapping = DependencyGraph(plan).expand_for_each_steps(
                    {"source": {"rows": [{"value": source}]}}
                )
                step = next(item for item in steps if item.step_id in mapping["read"])
            result = await pe._execute_tool_step(
                step,
                {"source": {"value": source}},
                {"metadata": {"run_id": "mcp-input-compatibility"}},
                0,
                None,
            )
    finally:
        request_tool_manifests_ctx.reset(token)
    assert result.success, result.error
    assert received == [{"data": expected, "count": 3}]
    ledger.claim.assert_awaited_once()
    ledger.close.assert_awaited_once()

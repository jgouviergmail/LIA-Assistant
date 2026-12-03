"""Actual engine and confirmed-tool doors reject an obsolete native binding."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.context import request_tool_manifests_ctx
from src.core.tool_outcome import explicit_success
from src.domains.agents.effects import invocation, runtime
from src.domains.agents.effects.confirmation import execute_tool_call_draft
from src.domains.agents.expressivity.activity import observe_activity
from src.domains.agents.nodes.react_egress_question import invoke_with_settlement
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.semantic.plan_proof_scope import (
    effect_proof_scope,
    effective_source_cutoff,
    plan_proof_config,
    plan_proof_scope,
)
from src.domains.agents.semantic.value_bindings import SEMANTIC_SOURCE_VALID_AFTER_KEY
from src.domains.agents.tools import tool_registry
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
from src.domains.agents.tools.tool_resolution import resolve_tool_instance
from src.domains.feature_switches import admission
from src.domains.skills.catalogue_manifests import read_skill_resource_catalogue_manifest
from src.domains.system_settings.models import SystemSetting, SystemSettingKey

pytestmark = pytest.mark.unit
_CUTOFF = "2026-11-28T12:00:00+00:00"
_ARGUMENTS = {"skill_name": "synthetic", "path": "template.md"}


@dataclass
class _RetainedTool:
    manifest: ToolManifest
    tool: StructuredTool
    calls: list[tuple[str, str]]
    authority: AsyncMock
    activity: AsyncMock
    proof: MagicMock


@pytest.fixture
def retained_tool(monkeypatch: pytest.MonkeyPatch) -> Iterator[_RetainedTool]:
    """Real declaration, registration and old snapshot; only external DB/store are fake."""
    manifest = read_skill_resource_catalogue_manifest
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    monkeypatch.setattr(pe.ToolRegistry, "_instance", None)
    monkeypatch.setattr(settings, "skills_enabled", True)
    runtime.reset_policy_cache()
    calls: list[tuple[str, str]] = []

    async def body(skill_name: str, path: str) -> dict[str, object]:
        calls.append((skill_name, path))
        return {"success": True, "message": "Synthetic resource"}

    tool = StructuredTool.from_function(
        coroutine=body, name=manifest.name, description="Harmless native execution witness."
    )
    tool_registry.register_external_tool(tool)
    authority = AsyncMock(spec=AsyncSession)
    authority.scalar.return_value = SystemSetting(
        key=SystemSettingKey.CAPABILITY_SKILLS_ENABLED, value="true", revision=1
    )

    @asynccontextmanager
    async def database_boundary() -> AsyncIterator[AsyncSession]:
        yield authority

    monkeypatch.setattr(admission, "get_db_context", database_boundary)
    monkeypatch.setattr(
        "src.domains.agents.context.store.get_tool_context_store", AsyncMock(return_value=None)
    )
    activity = AsyncMock(wraps=observe_activity)
    proof = MagicMock(wraps=effect_proof_scope)
    monkeypatch.setattr(invocation, "observe_activity", activity)
    monkeypatch.setattr(invocation, "effect_proof_scope", proof)
    offered = [manifest]
    token = request_tool_manifests_ctx.set(offered)
    try:
        yield _RetainedTool(manifest, tool, calls, authority, activity, proof)
        assert request_tool_manifests_ctx.get() is offered
    finally:
        request_tool_manifests_ctx.reset(token)
        runtime.reset_policy_cache()


def _config() -> RunnableConfig:
    return plan_proof_config(
        {
            "metadata": {"run_id": "native-admission-flow"},
            "configurable": {
                "thread_id": "native-admission-thread",
                SEMANTIC_SOURCE_VALID_AFTER_KEY: _CUTOFF,
            },
        }
    )


def _withdraw(
    tool: _RetainedTool, monkeypatch: pytest.MonkeyPatch, source: Literal["deployment", "operator"]
) -> None:
    if source == "deployment":
        monkeypatch.setattr(settings, "skills_enabled", False)
    else:
        tool.authority.scalar.return_value = SystemSetting(
            key=SystemSettingKey.CAPABILITY_SKILLS_ENABLED, value="false", revision=2
        )
    # The turn still holds the exact old callable; admission must decide again.
    assert resolve_tool_instance(tool.manifest.name) is tool.tool


def _no_work(tool: _RetainedTool) -> None:
    assert tool.calls == []
    tool.activity.assert_not_awaited()
    tool.proof.assert_not_called()


def _typed_refusal(result: object) -> None:
    assert not explicit_success(result)
    assert isinstance(result, dict)
    assert result["error_code"] == "CAPABILITY_DISABLED"
    metadata = result["metadata"]
    assert isinstance(metadata, dict)
    context = metadata["context"]
    assert isinstance(context, dict)
    assert context["reason"] == "CAPABILITY_DISABLED"


@pytest.mark.parametrize("source", ["deployment", "operator"])
async def test_pipeline_plan_refuses_an_old_binding_without_advancing_proof(
    retained_tool: _RetainedTool,
    monkeypatch: pytest.MonkeyPatch,
    source: Literal["deployment", "operator"],
) -> None:
    _withdraw(retained_tool, monkeypatch, source)
    config = _config()
    plan = ExecutionPlan(
        plan_id="native-admission-plan",
        user_id=str(uuid4()),
        session_id="native-admission-thread",
        steps=[
            ExecutionStep(
                step_id="read_resource",
                step_type=StepType.TOOL,
                tool_name=retained_tool.manifest.name,
                agent_name=retained_tool.manifest.agent,
                parameters=dict(_ARGUMENTS),
            )
        ],
    )

    result = await pe.execute_plan_parallel(plan, config, "native-admission-flow")

    failed = result.completed_steps["read_resource"]
    assert failed["success"] is False
    assert failed["error_code"] == "CAPABILITY_DISABLED"
    assert result.semantic_source_valid_after == _CUTOFF
    assert effective_source_cutoff(config) == _CUTOFF
    assert result.registry == {}
    _no_work(retained_tool)


@pytest.mark.parametrize("source", ["deployment", "operator"])
async def test_react_settlement_refuses_an_old_binding_before_activity_and_proof(
    retained_tool: _RetainedTool,
    monkeypatch: pytest.MonkeyPatch,
    source: Literal["deployment", "operator"],
) -> None:
    wrapper = ReactToolWrapper(retained_tool.tool)
    _withdraw(retained_tool, monkeypatch, source)
    config = _config()

    with plan_proof_scope(config):
        result: object = await invoke_with_settlement(
            wrapper, _ARGUMENTS, timeout=2, state={}, tool_name=retained_tool.manifest.name
        )

    _typed_refusal(result)
    assert effective_source_cutoff(config) == _CUTOFF
    _no_work(retained_tool)


@pytest.mark.parametrize("source", ["deployment", "operator"])
async def test_generic_confirmed_tool_draft_replays_the_gate_and_refuses_withdrawal(
    retained_tool: _RetainedTool,
    monkeypatch: pytest.MonkeyPatch,
    source: Literal["deployment", "operator"],
) -> None:
    draft = {
        "tool_name": retained_tool.manifest.name,
        "tool_args": dict(_ARGUMENTS),
        "draft_id": "confirmed-before-withdrawal",
    }
    _withdraw(retained_tool, monkeypatch, source)
    config = _config()

    with plan_proof_scope(config):
        result = await execute_tool_call_draft(draft, uuid4(), None)

    _typed_refusal(result)
    assert effective_source_cutoff(config) == _CUTOFF
    _no_work(retained_tool)


async def test_enabled_control_reaches_the_same_react_body_and_instrumentation(
    retained_tool: _RetainedTool,
) -> None:
    """The zero-body assertions above cannot pass merely through an uncallable fixture."""
    result: object = await invoke_with_settlement(
        ReactToolWrapper(retained_tool.tool),
        _ARGUMENTS,
        timeout=2,
        state={},
        tool_name=retained_tool.manifest.name,
    )

    assert explicit_success(result)
    assert retained_tool.calls == [("synthetic", "template.md")]
    retained_tool.activity.assert_awaited_once()
    retained_tool.proof.assert_called_once()

"""Stored account preferences remain authoritative through every native entry point."""

from __future__ import annotations

import ast
import asyncio
import importlib
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Literal
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import BaseTool, InjectedToolArg, StructuredTool
from pydantic import BaseModel

from src.core.context import request_tool_manifests_ctx
from src.core.i18n import get_locale_for_language, language_scope
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.effects import runtime as effect_runtime
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.models import create_initial_state
from src.domains.agents.orchestration.parallel_executor import execute_plan_parallel
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.registry import agent_registry
from src.domains.agents.registry.catalogue import CostProfile, PermissionProfile, ToolManifest
from src.domains.agents.tools import tool_registry
from src.domains.agents.tools.decorators import with_user_preferences
from src.domains.agents.tools.output import UnifiedToolOutput
from tests.helpers.runtime_context import (
    installed_runtime_context,
    make_runtime_context,
    make_tool_runtime,
)
from tests.unit.domains.agents.nodes.react_execution_harness import execution_graph, state_result

pytestmark = pytest.mark.unit
_NAME = "get_preference_authority_probe_tool"
_ACCOUNTS = {
    UUID(int=1): ("Asia/Tokyo", "fr", "fr-FR"),
    UUID(int=2): ("America/New_York", "en", "en-US"),
}
type Observation = tuple[UUID, str, str | None]


async def _preferences(runtime: ToolRuntime[LiaRuntimeContext, object]) -> tuple[str, str, str]:
    """Yield across accounts to expose accidental singleton preference state."""
    await asyncio.sleep(0)
    return _ACCOUNTS[runtime.context.user_id]


def _probe(observations: list[Observation]) -> StructuredTool:
    @with_user_preferences
    async def read(
        runtime: Annotated[ToolRuntime[LiaRuntimeContext, object], InjectedToolArg],
        user_timezone: Annotated[str, InjectedToolArg] = "UTC",
        locale: Annotated[str | None, InjectedToolArg] = None,
    ) -> UnifiedToolOutput:
        """Expose the preferences the tool body actually received."""
        observations.append((runtime.context.user_id, user_timezone, locale))
        return UnifiedToolOutput.data_success(
            message="Preferences observed",
            structured_data={"timezone": user_timezone, "locale": locale},
        )

    return StructuredTool.from_function(
        coroutine=read, name=_NAME, description="Observe preferences"
    )


@pytest.fixture
def native_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[StructuredTool, list[Observation]]]:
    """Keep real native invocation and isolate only persistence and account transport."""
    monkeypatch.setattr(agent_registry, "_global_registry", agent_registry.AgentRegistry())
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    monkeypatch.setattr(
        "src.domains.agents.tools.runtime_helpers.get_user_preferences", _preferences
    )
    monkeypatch.setattr(
        "src.domains.agents.context.store.get_tool_context_store", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(
        "src.domains.agents.orchestration.parallel_executor._load_execution_contexts",
        AsyncMock(return_value={}),
    )
    manifest = ToolManifest(
        name=_NAME,
        agent="probe_agent",
        description="Observe preferences",
        parameters=[],
        outputs=[],
        cost=CostProfile(est_tokens_in=1, est_tokens_out=1),
        permissions=PermissionProfile(required_scopes=[]),
        mutation_policy="read",
        tool_category="search",
    )
    agent_registry.get_global_registry().register_tool_manifest(manifest)
    observations: list[Observation] = []
    probe = _probe(observations)
    tool_registry.register_external_tool(probe)
    token = request_tool_manifests_ctx.set([manifest])
    effect_runtime.reset_policy_cache()
    try:
        with treatment_collector():
            yield probe, observations
    finally:
        request_tool_manifests_ctx.reset(token)
        effect_runtime.reset_policy_cache()


@pytest.mark.parametrize("spoof", [False, True])
async def test_actual_ainvoke_defaults_and_spoof_cannot_replace_account_preferences(
    native_probe: tuple[StructuredTool, list[Observation]],
    spoof: bool,
) -> None:
    probe, observed = native_probe

    async def invoke(user: UUID) -> None:
        arguments: dict[str, object] = {"runtime": make_tool_runtime(user_id=user)}
        if spoof:
            arguments.update(user_timezone="Europe/London", locale="de-DE")
        result = await probe.ainvoke(arguments)
        assert isinstance(result, UnifiedToolOutput) and result.success

    await asyncio.gather(*(invoke(user) for user in _ACCOUNTS))
    assert len(observed) == len(_ACCOUNTS)
    assert set(observed) == {(user, tz, locale) for user, (tz, _, locale) in _ACCOUNTS.items()}


async def _pipeline(user: UUID, parameters: dict[str, object]) -> None:
    context = make_runtime_context(user_id=user, execution_mode="pipeline")
    plan = ExecutionPlan(
        plan_id=str(user),
        user_id=str(user),
        session_id=str(user),
        steps=[
            ExecutionStep(
                step_id="read",
                step_type=StepType.TOOL,
                agent_name="probe_agent",
                tool_name=_NAME,
                parameters=parameters,
            )
        ],
    )
    with installed_runtime_context(context):
        outcome = await execute_plan_parallel(plan, {"metadata": {"run_id": str(user)}}, str(user))
    assert "read" in outcome.completed_steps
    assert "error" not in outcome.completed_steps["read"]


async def _react(user: UUID, parameters: dict[str, object]) -> None:
    state = create_initial_state(user, session_id=str(user), run_id=str(user))
    state["messages"] = [
        AIMessage(
            content="",
            tool_calls=[{"name": _NAME, "id": "read", "args": parameters, "type": "tool_call"}],
        )
    ]
    state["react_tool_names"] = [_NAME]
    state["react_hitl_map"] = {_NAME: False}
    state["react_iteration"] = 1
    context = make_runtime_context(user_id=user, execution_mode="react")
    result = state_result(await execution_graph().ainvoke(state, context=context))
    answers = [message for message in result["messages"] if isinstance(message, ToolMessage)]
    assert len(answers) == 1 and answers[0].status == "success"


@pytest.mark.parametrize("engine", ["pipeline", "react"])
@pytest.mark.parametrize("spoof", [False, True])
async def test_engines_use_each_accounts_preferences_under_concurrency(
    native_probe: tuple[StructuredTool, list[Observation]],
    engine: Literal["pipeline", "react"],
    spoof: bool,
) -> None:
    parameters: dict[str, object] = (
        {"user_timezone": "Europe/London", "locale": "de-DE"} if spoof else {}
    )
    execute = _pipeline if engine == "pipeline" else _react
    await asyncio.gather(*(execute(user, dict(parameters)) for user in _ACCOUNTS))
    assert len(native_probe[1]) == len(_ACCOUNTS)
    assert set(native_probe[1]) == {
        (user, tz, locale) for user, (tz, _, locale) in _ACCOUNTS.items()
    }


@pytest.mark.parametrize("runtime_present", [False, True])
async def test_failed_or_missing_runtime_uses_declared_fallback_not_spoof(
    monkeypatch: pytest.MonkeyPatch,
    runtime_present: bool,
) -> None:
    @with_user_preferences
    async def read(
        runtime: object = None, user_timezone: str = "UTC", locale: str | None = None
    ) -> tuple[str, str | None]:
        return user_timezone, locale

    fetch = AsyncMock(side_effect=RuntimeError("unavailable"))
    monkeypatch.setattr(
        "src.domains.agents.tools.runtime_helpers.get_user_preferences",
        fetch,
    )
    with language_scope("de"):
        result = await read(
            runtime=make_tool_runtime() if runtime_present else None,
            user_timezone="Asia/Tokyo",
            locale="ja-JP",
        )
    assert result == ("UTC", get_locale_for_language("de"))
    assert fetch.await_count == int(runtime_present)


def _preference_tools() -> Iterator[BaseTool]:
    root = Path(__file__).resolve().parents[5] / "src/domains/agents/tools"
    for path in sorted(root.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [
            node.name
            for node in tree.body
            if isinstance(node, ast.AsyncFunctionDef)
            and any(
                isinstance(decorator, ast.Name) and decorator.id == "with_user_preferences"
                for decorator in node.decorator_list
            )
        ]
        if not names:
            continue
        module = importlib.import_module(f"src.domains.agents.tools.{path.stem}")
        for name in names:
            candidate = getattr(module, name)
            assert isinstance(candidate, BaseTool), name
            yield candidate


def test_every_preference_wrapper_keeps_injection_private_and_voice_model_typed() -> None:
    found = list(_preference_tools())
    assert found, "Discovery must exercise real decorated tools"
    violations: list[str] = []
    for candidate in found:
        schema = candidate.tool_call_schema
        assert isinstance(schema, type) and issubclass(schema, BaseModel), candidate.name
        full_schema = candidate.get_input_schema()
        assert issubclass(full_schema, BaseModel)
        assert {"runtime", "user_timezone", "locale"} <= full_schema.model_fields.keys()
        exposed = {"runtime", "user_timezone", "locale"} & schema.model_fields.keys()
        if exposed:
            violations.append(f"{candidate.name}: {sorted(exposed)}")
    assert violations == []

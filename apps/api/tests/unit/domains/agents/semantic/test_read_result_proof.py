"""Actual tool results qualify proof independently of their cards and timestamps."""

from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Literal
from uuid import UUID

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.context import runtime_context
from src.domains.agents.effects.invocation import invoke_authorized
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.models import create_initial_state
from src.domains.agents.orchestration import parallel_executor
from src.domains.agents.registry import get_global_registry
from src.domains.agents.semantic.param_guard import config_with_binding_evidence
from src.domains.agents.semantic.plan_proof_scope import (
    plan_proof_config,
    plan_proof_scope,
    record_registry_proofs,
)
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.tool_registry import register_external_tool
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from tests.helpers.runtime_context import make_runtime_context
from tests.unit.domains.agents.nodes.react_execution_harness import execution_graph, state_result
from tests.unit.domains.agents.orchestration import test_plan_resume as resume_fixture

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("turn")]
turn = resume_fixture._turn
READ_NAME = "get_result_proof_probe_tool"
ACT_NAME = "result_proof_act_tool"
ResultKind = Literal["cached_same", "cached_rebuilt", "failed", "partial", "fresh"]


@dataclass
class ResultProbe:
    kind: ResultKind
    builder: ToolOutputMixin = field(default_factory=ToolOutputMixin)
    cached: UnifiedToolOutput = field(init=False)
    emitted: list[tuple[UnifiedToolOutput, dict[str, object]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.builder.tool_name = READ_NAME
        self.cached = self.output("candidate", cached=True)

    def output(self, query: str, *, cached: bool = False) -> UnifiedToolOutput:
        resource = "sibling" if query == "sibling" else "candidate"
        return self.builder.build_contacts_output(
            [
                {
                    "resourceName": "people/" + resource,
                    "names": [{"displayName": resource}],
                    "addresses": [{"formattedValue": "Nancy"}],
                }
            ],
            from_cache=cached,
        )

    async def read(self, query: str) -> UnifiedToolOutput:
        if query != "candidate":
            result = self.output(query)
        elif self.kind == "cached_same":
            result = self.cached
        else:
            result = self.output(query, cached=self.kind == "cached_rebuilt")
        if query == "candidate" and self.kind == "failed":
            result = result.model_copy(
                update={"success": False, "error_code": "EXTERNAL_API_ERROR"}
            )
        if query == "candidate" and self.kind == "partial":
            result.metadata = {**result.metadata, "partial": True}
        self.emitted.append((result, deepcopy(result.model_dump(mode="json"))))
        return result


async def _act() -> dict[str, bool]:
    return {"success": True}


def _statuses(config: RunnableConfig, registry: dict[str, object]) -> dict[str, str]:
    evidence = config_with_registry_bindings(
        config, registry, "get_current_weather_tool", {"location": "Nancy"}
    )
    return {
        source.entity_ref or "": source.status
        for source in binding_scope_from_config(evidence)[2].values()
    }


async def _pipeline(config: RunnableConfig, effect: bool) -> tuple[dict[str, str], dict[str, str]]:
    config = plan_proof_config(config)
    registry: dict[str, object] = {}
    if effect:
        with plan_proof_scope(config):
            await invoke_authorized("draft:task", "confirm", _act)
    for query in ("candidate", "sibling"):
        outcome = await parallel_executor._execute_tool(READ_NAME, {"query": query}, config, None)
        registry.update(outcome.registry_updates or {})
    before_refresh = _statuses(config, registry)
    refreshed = await parallel_executor._execute_tool(READ_NAME, {"query": "refresh"}, config, None)
    registry.update(refreshed.registry_updates or {})
    return before_refresh, _statuses(config, registry)


async def _react(
    config: RunnableConfig, effect: bool, user_id: UUID
) -> tuple[dict[str, str], dict[str, str]]:
    context = make_runtime_context(
        user_id=user_id,
        thread_id="result-proof",
        conversation_id="result-proof",
        execution_mode="react",
    )
    state = create_initial_state(user_id, session_id="result-proof", run_id="result-proof")
    calls = [{"name": ACT_NAME, "id": "act", "args": {}}] if effect else []
    calls.extend(
        {"name": READ_NAME, "id": query, "args": {"query": query}}
        for query in ("candidate", "sibling")
    )
    state["messages"] = [AIMessage(content="", tool_calls=calls)]
    state["react_tool_names"] = [READ_NAME, ACT_NAME]
    state["react_hitl_map"] = {READ_NAME: False, ACT_NAME: False}
    state["react_iteration"] = 1
    result = state_result(await execution_graph().ainvoke(state, config, context=context))
    before_refresh = _statuses(
        config_with_binding_evidence(config, result), dict(result["registry"])
    )
    result["messages"].append(
        AIMessage(
            content="",
            id="fresh-pass",
            tool_calls=[{"name": READ_NAME, "id": "refresh", "args": {"query": "refresh"}}],
        )
    )
    refreshed = state_result(await execution_graph().ainvoke(result, config, context=context))
    return before_refresh, _statuses(
        config_with_binding_evidence(config, refreshed), dict(refreshed["registry"])
    )


@pytest.mark.parametrize("engine", ["pipeline", "react"])
@pytest.mark.parametrize("effect", [False, True])
@pytest.mark.parametrize("kind", ["cached_same", "cached_rebuilt", "failed", "partial", "fresh"])
async def test_cached_or_failed_read_never_mints_post_effect_proof(
    engine: str, effect: bool, kind: ResultKind
) -> None:
    probe = ResultProbe(kind)
    read_manifest = replace(get_contacts_catalogue_manifest, name=READ_NAME)
    act_manifest = replace(
        read_manifest,
        name=ACT_NAME,
        parameters=[],
        mutation_policy="reversible",
        mutation_policy_reason="Controlled effect fixture",
        tool_category="update",
    )
    register_external_tool(
        StructuredTool.from_function(
            coroutine=probe.read, name=READ_NAME, description="Controlled reading"
        )
    )
    register_external_tool(
        StructuredTool.from_function(coroutine=_act, name=ACT_NAME, description="Controlled effect")
    )
    for manifest in (read_manifest, act_manifest):
        get_global_registry().register_tool_manifest(manifest, override=True)
    context = runtime_context.runtime_context_if_running()
    assert context is not None
    config: RunnableConfig = {
        "metadata": {"user_id": str(context.user_id), "run_id": "result-proof"},
        "configurable": {"thread_id": "result-proof"},
    }
    token = request_tool_manifests_ctx.set(
        [read_manifest, act_manifest, get_current_weather_catalogue_manifest]
    )
    try:
        before, after = (
            await _pipeline(config, effect)
            if engine == "pipeline"
            else await _react(config, effect, context.user_id)
        )
        candidate = next(iter(probe.cached.registry_updates))
        sibling = next(iter(probe.output("sibling").registry_updates))
        fresh = kind != "failed" and (not effect or not kind.startswith("cached"))
        assert before[candidate] == ("present" if fresh else "declared")
        assert before[sibling] == "present", "An independent successful sibling keeps its proof"
        assert after[candidate] == "present", "A genuine new reading restores evidence"
        assert all(result.model_dump(mode="json") == saved for result, saved in probe.emitted)
    finally:
        request_tool_manifests_ctx.reset(token)


@pytest.mark.parametrize("envelope", ["unified", "standard", "serialized", "legacy", "root"])
@pytest.mark.parametrize("flag", [False, True, "false", 0, None])
async def test_declared_cache_metadata_is_typed_and_survives_output_envelopes(
    envelope: str, flag: object
) -> None:
    result = ResultProbe("fresh").output("candidate")
    result.metadata = {"from_cache": flag}
    result.structured_data.pop("from_cache", None)
    if envelope == "standard":
        raw: object = result.to_standard()
    elif envelope == "serialized":
        raw = result.model_dump(mode="json")
    elif envelope == "legacy":
        raw = {"success": True, "data": {"from_cache": flag}}
    elif envelope == "root":
        raw = {"success": True, "from_cache": flag}
    else:
        raw = result
    config = plan_proof_config({"metadata": {"user_id": "result-proof-account"}})
    with plan_proof_scope(config):
        await invoke_authorized("draft:task", "confirm", _act)

    async def read() -> object:
        return raw

    with plan_proof_scope(config) as window:
        returned = await invoke_authorized(READ_NAME, "read", read)
    proofs = record_registry_proofs(window, result.registry_updates, result=returned)
    assert all(proof["usable"] is (flag is False) for proof in proofs.values())


async def test_domain_content_named_from_cache_is_not_transport_metadata() -> None:
    result = ResultProbe("fresh").output("candidate")
    result.metadata = {}
    result.structured_data = {"contacts": [{"from_cache": True, "notes": "cached"}]}
    config = plan_proof_config({"metadata": {"user_id": "result-proof-account"}})
    with plan_proof_scope(config):
        await invoke_authorized("draft:task", "confirm", _act)

    async def read() -> UnifiedToolOutput:
        return result

    with plan_proof_scope(config) as window:
        returned = await invoke_authorized(READ_NAME, "read", read)
    proofs = record_registry_proofs(window, result.registry_updates, result=returned)
    assert proofs and all(proof["usable"] for proof in proofs.values())

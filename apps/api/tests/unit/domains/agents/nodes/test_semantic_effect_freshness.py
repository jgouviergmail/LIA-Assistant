"""Actual ReAct execution must retain only proof observed after an admitted effect."""

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.models import create_initial_state
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.tool_registry import register_external_tool
from tests.helpers.runtime_context import make_runtime_context
from tests.unit.domains.agents.nodes.react_execution_harness import execution_graph, state_result

pytestmark = pytest.mark.unit


@pytest.fixture
def contracts(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[ToolManifest]]:
    async def no_store() -> None:
        return None

    monkeypatch.setattr("src.domains.agents.context.store.get_tool_context_store", no_store)
    manifests: list[ToolManifest] = []
    token = request_tool_manifests_ctx.set(manifests)
    try:
        with treatment_collector():
            yield manifests
    finally:
        request_tool_manifests_ctx.reset(token)


@pytest.mark.parametrize("draft_only", [False, True])
async def test_completion_bounds_inflight_evidence_but_draft_preparation_keeps_proof(
    contracts: list[ToolManifest], draft_only: bool
) -> None:
    name = "get_freshness_probe_" + uuid4().hex + "_tool"
    observed: list[datetime] = []

    async def operation(query: str) -> UnifiedToolOutput:
        builder = ToolOutputMixin()
        builder.tool_name = name
        result = builder.build_contacts_output(
            [{"resourceName": "people/probe", "names": [{"displayName": query}]}], query=query
        )
        observed.extend(item.meta.timestamp for item in result.registry_updates.values())
        await asyncio.sleep(0)
        return result

    manifest = replace(
        get_contacts_catalogue_manifest,
        name=name,
        tool_category="update" if draft_only else "search",
        mutation_policy="draft" if draft_only else "read",
        delegates_execution=not draft_only,
        result_reuse_ttl_seconds=None,
    )
    contracts.append(manifest)
    register_external_tool(
        StructuredTool.from_function(coroutine=operation, name=name, description="Fixture")
    )
    user = uuid4()
    state = create_initial_state(user, session_id="freshness", run_id="freshness")
    state["messages"] = [
        AIMessage(content="", tool_calls=[{"name": name, "id": "probe", "args": {"query": "Ada"}}])
    ]
    state["react_tool_names"] = [name]
    state["react_hitl_map"] = {name: False}
    state["react_iteration"] = 1
    context = make_runtime_context(
        user_id=user, thread_id="freshness", conversation_id="freshness", execution_mode="react"
    )
    result = state_result(await execution_graph().ainvoke(state, context=context))
    assert observed, "The actual tool body must run"
    assert result["registry"], "Canonical historical cards must survive invalidation"
    cutoff = result.get("semantic_source_valid_after")
    if draft_only:
        assert cutoff is None
    else:
        assert cutoff is not None
        assert datetime.fromisoformat(cutoff) > max(observed)

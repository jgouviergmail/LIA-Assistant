"""General identifiers keep native reference admission outside situated role proofs."""

from collections.abc import Awaitable, Callable
from uuid import uuid4

import pytest
from langchain_core.tools import StructuredTool

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.drive.catalogue_manifests import read_document_catalogue_manifest
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.tasks.catalogue_manifests import get_tasks_catalogue_manifest
from src.domains.agents.tools import tool_registry

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("kind", ["file", "task"])
async def test_selected_identifier_reaches_consumer_without_a_location_role_proof(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    manifest = read_document_catalogue_manifest if kind == "file" else get_tasks_catalogue_manifest
    name = "file_id" if kind == "file" else "task_id"
    key = "files" if kind == "file" else "tasks"
    calls: list[str] = []

    async def read_file(file_id: str) -> dict[str, bool]:
        calls.append(file_id)
        return {"success": True}

    async def read_task(task_id: str) -> dict[str, bool]:
        calls.append(task_id)
        return {"success": True}

    body: Callable[[str], Awaitable[dict[str, bool]]] = read_file if kind == "file" else read_task
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    monkeypatch.setattr(pe.ToolRegistry, "_instance", None)
    tool_registry.register_external_tool(
        StructuredTool.from_function(coroutine=body, name=manifest.name, description="Safe reader")
    )
    item: dict[str, object] = {
        "id": "chosen",
        "type": kind.upper(),
        "payload": {"id": "provider-selected-id"},
        "meta": {"tool_name": "historical_reader"},
    }
    token = request_tool_manifests_ctx.set([manifest])
    try:
        result = await pe._execute_tool_step(
            ExecutionStep(
                step_id="consume",
                step_type=StepType.TOOL,
                tool_name=manifest.name,
                agent_name=manifest.agent,
                parameters={name: f"$steps.shown.{key}[0].id"},
            ),
            {"shown": {key: [{"id": "provider-selected-id", "_registry_id": "chosen"}]}},
            {"metadata": {"user_id": str(uuid4())}},
            0,
            None,
            accumulated_registry={"chosen": item},
        )
        assert result.success, result.error
        assert calls == ["provider-selected-id"]
    finally:
        request_tool_manifests_ctx.reset(token)

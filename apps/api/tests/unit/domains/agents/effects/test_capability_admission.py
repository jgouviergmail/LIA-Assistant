"""Retained native callables still obey a capability withdrawn after binding."""

from collections.abc import Iterator
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from langchain_core.tools import StructuredTool

from src.core.config import settings
from src.core.context import request_tool_manifests_ctx
from src.core.tool_outcome import explicit_success
from src.domains.agents.effects import invocation, runtime
from src.domains.agents.expressivity.activity import observe_activity
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.tools import tool_registry
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.skills import catalogue_manifests

pytestmark = pytest.mark.unit


@pytest.fixture
def skill_manifest(monkeypatch: pytest.MonkeyPatch) -> Iterator[ToolManifest]:
    """Install real declaration and real registration, retaining the offered snapshot."""
    manifest = next(
        item
        for item in vars(catalogue_manifests).values()
        if isinstance(item, ToolManifest) and item.name == "read_skill_resource"
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    runtime.reset_policy_cache()
    token = request_tool_manifests_ctx.set([manifest])
    try:
        yield manifest
    finally:
        request_tool_manifests_ctx.reset(token)
        runtime.reset_policy_cache()


async def test_retained_registered_skill_is_refused_before_activity(
    skill_manifest: ToolManifest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turning the deployment off after offering makes zero calls to the body."""
    calls: list[str] = []

    async def body() -> dict[str, object]:
        calls.append("body")
        return {"success": True}

    bound = StructuredTool.from_function(
        coroutine=body, name=skill_manifest.name, description="No-effect native witness."
    )
    tool_registry.register_external_tool(bound)
    activity = AsyncMock(wraps=observe_activity)
    monkeypatch.setattr(invocation, "observe_activity", activity)
    monkeypatch.setattr(settings, "skills_enabled", False)
    result = await bound.ainvoke({})
    assert not explicit_success(result)
    assert result["error_code"] == "CAPABILITY_DISABLED"
    assert result["metadata"]["context"]["reason"] == "CAPABILITY_DISABLED"
    assert calls == []
    activity.assert_not_awaited()


async def test_unrelated_query_tool_does_not_inherit_skills_switch(
    skill_manifest: ToolManifest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sharing query_agent is not membership of the skills binding unit."""
    unrelated = replace(skill_manifest, name="get_unrelated_fixture", binding_unit=None)
    agent_registry.get_global_registry().register_tool_manifest(unrelated)
    calls: list[str] = []

    async def body() -> dict[str, object]:
        calls.append("body")
        return {"success": True}

    monkeypatch.setattr(settings, "skills_enabled", False)
    bound = StructuredTool.from_function(
        coroutine=body, name=unrelated.name, description="Independent read witness."
    )
    tool_registry.register_external_tool(bound)
    assert explicit_success(await bound.ainvoke({}))
    assert calls == ["body"]


async def test_renamed_registered_copy_has_one_gate_for_its_current_identity(
    skill_manifest: ToolManifest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Safe error adaptation must not add an invisible old-name gate on re-registration."""
    other = replace(skill_manifest, name="get_unrelated_fixture", binding_unit=None)
    agent_registry.get_global_registry().register_tool_manifest(other)
    calls: list[str] = []

    async def body() -> dict[str, object]:
        calls.append("body")
        return {"success": True}

    original = StructuredTool.from_function(
        coroutine=body, name=skill_manifest.name, description="Safe renamed read"
    )
    tool_registry.register_external_tool(original)
    renamed = original.model_copy(update={"name": other.name})
    tool_registry.register_external_tool(renamed)
    monkeypatch.setattr(settings, "skills_enabled", False)
    assert not explicit_success(await original.ainvoke({}))
    assert explicit_success(await renamed.ainvoke({}))
    assert calls == ["body"]


async def test_generic_invocation_preserves_success_and_unrelated_exceptions() -> None:
    """The authority seam cannot turn an arbitrary T into a tool failure dictionary."""
    returned = object()
    failure = ValueError("controlled body exception")

    async def succeeds() -> object:
        return returned

    async def fails() -> object:
        raise failure

    assert await invocation.invoke_authorized("get_unowned_fixture", "read", succeeds) is returned
    with pytest.raises(ValueError) as caught:
        await invocation.invoke_authorized("get_unowned_fixture", "read", fails)
    assert caught.value is failure


async def test_capability_refusal_remains_typed_before_tool_adaptation(
    skill_manifest: ToolManifest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Generic invocation raises the refusal; the registered tool owns its result format."""
    monkeypatch.setattr(settings, "skills_enabled", False)

    async def forbidden() -> object:
        pytest.fail("A refused invocation cannot execute")

    with pytest.raises(CapabilityAdmissionError) as caught:
        await invocation.invoke_authorized(skill_manifest.name, "read", forbidden)
    assert caught.value.capability is PlatformCapability.SKILLS

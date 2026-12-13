"""A capability can withdraw a binding unit without hiding its shared agent."""

from collections.abc import Sequence
from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from src.core.config import settings
from src.core.context import get_request_tool_manifests, request_tool_manifests_ctx
from src.domains.agents.query.catalogue_manifests import local_query_engine_catalogue_manifest
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.semantic_inventory import collect_static_manifests
from src.domains.agents.services.planner_capability_filter import without_disabled_capability_tools
from src.domains.agents.services.turn_catalogue import build_turn_catalogue
from src.domains.feature_switches import registry as capabilities
from src.domains.feature_switches import registry_checks
from src.domains.skills.catalogue_manifests import SKILLS_BINDING_UNIT

pytestmark = pytest.mark.unit


def _registry(manifests: list[ToolManifest]) -> AgentRegistry:
    """Build the real manifest store without loading or invoking tool instances."""
    registry = AgentRegistry()
    for manifest in manifests:
        registry.register_tool_manifest(manifest)
    return registry


@pytest.fixture
def skill_manifests() -> list[ToolManifest]:
    """Discover unit membership from native declarations, including optional tools."""
    manifests = [
        manifest
        for manifest in collect_static_manifests()
        if manifest.binding_unit == SKILLS_BINDING_UNIT
    ]
    assert manifests
    return manifests


@pytest.mark.parametrize("deployment", [False, True])
@pytest.mark.parametrize("operator", [False, True])
async def test_skill_switch_removes_its_unit_and_preserves_shared_query_agent(
    monkeypatch: pytest.MonkeyPatch,
    skill_manifests: list[ToolManifest],
    deployment: bool,
    operator: bool,
) -> None:
    """Deployment and operator ceilings both govern the unit's public offer."""
    spec = capabilities.CAPABILITY_SPECS[capabilities.PlatformCapability.SKILLS]
    for capability in capabilities.CAPABILITY_SPECS.values():
        monkeypatch.setattr(settings, capability.env_flag, True)
    monkeypatch.setattr(settings, spec.env_flag, deployment)

    def switches(keys: Sequence[str]) -> dict[str, bool]:
        return {key: operator if key == spec.setting_key else True for key in keys}

    monkeypatch.setattr(capabilities, "read_settings", AsyncMock(side_effect=switches))
    manifests = [*skill_manifests, local_query_engine_catalogue_manifest]
    registry = _registry(manifests)
    offered = await without_disabled_capability_tools(manifests, registry)
    assert local_query_engine_catalogue_manifest in offered
    assert {m.name for m in offered if m.binding_unit == SKILLS_BINDING_UNIT} == (
        {m.name for m in skill_manifests} if deployment and operator else set()
    )
    assert registry.list_tool_manifests() == manifests


@pytest.mark.parametrize("capability", list(capabilities.PlatformCapability))
async def test_a_store_failure_preserves_each_deployment_ceiling(
    monkeypatch: pytest.MonkeyPatch, capability: capabilities.PlatformCapability
) -> None:
    """A failed bulk read has the same deployment bound as a single switch read."""
    for spec in capabilities.CAPABILITY_SPECS.values():
        monkeypatch.setattr(settings, spec.env_flag, True)
    monkeypatch.setattr(settings, capabilities.CAPABILITY_SPECS[capability].env_flag, False)
    monkeypatch.setattr(
        capabilities, "read_settings", AsyncMock(side_effect=RuntimeError("store unavailable"))
    )
    assert await capabilities.disabled_capabilities() == frozenset({capability})


def test_unknown_binding_unit_is_refused_by_the_boot_guard(
    monkeypatch: pytest.MonkeyPatch, skill_manifests: list[ToolManifest]
) -> None:
    """An absent unit cannot silently leave a disabled capability offered."""
    capability = capabilities.PlatformCapability.SKILLS
    monkeypatch.setattr(settings, "skills_enabled", True)
    monkeypatch.setattr(
        capabilities,
        "CAPABILITY_SPECS",
        {capability: capabilities.CAPABILITY_SPECS[capability]},
    )
    renamed = [replace(m, binding_unit="misspelled") for m in skill_manifests]
    with pytest.raises(AssertionError, match="binding unit"):
        registry_checks.assert_capability_tools_exist(_registry(renamed))


def test_known_binding_unit_passes_and_disabled_unit_may_be_absent(
    monkeypatch: pytest.MonkeyPatch, skill_manifests: list[ToolManifest]
) -> None:
    capability = capabilities.PlatformCapability.SKILLS
    monkeypatch.setattr(
        capabilities,
        "CAPABILITY_SPECS",
        {capability: capabilities.CAPABILITY_SPECS[capability]},
    )
    monkeypatch.setattr(settings, "skills_enabled", True)
    registry_checks.assert_capability_tools_exist(_registry(skill_manifests))
    monkeypatch.setattr(settings, "skills_enabled", False)
    registry_checks.assert_capability_tools_exist(_registry([]))


@pytest.mark.parametrize("media_enabled", [False, True])
@pytest.mark.parametrize("media_ai_enabled", [False, True])
@pytest.mark.parametrize("rag_enabled", [False, True])
async def test_media_ai_and_rag_switches_preserve_independent_read_families(
    monkeypatch: pytest.MonkeyPatch,
    media_enabled: bool,
    media_ai_enabled: bool,
    rag_enabled: bool,
) -> None:
    """Private workshops own no agent; media AI is independent of native reads."""
    for spec in capabilities.CAPABILITY_SPECS.values():
        monkeypatch.setattr(settings, spec.env_flag, True)
    monkeypatch.setattr(settings, "media_enabled", media_enabled)
    monkeypatch.setattr(settings, "media_ai_enabled", media_ai_enabled)
    monkeypatch.setattr(settings, "rag_spaces_enabled", rag_enabled)
    monkeypatch.setattr(
        capabilities,
        "read_settings",
        AsyncMock(side_effect=lambda keys: dict.fromkeys(keys, True)),
    )
    native = collect_static_manifests()
    offered = await without_disabled_capability_tools(native, _registry(native))
    for capability, enabled in (
        (capabilities.PlatformCapability.MEDIA, media_enabled),
        (capabilities.PlatformCapability.RAG_SPACES, rag_enabled),
    ):
        agents = capabilities.CAPABILITY_SPECS[capability].agents
        expected = {m.name for m in native if m.agent in agents}
        assert expected
        assert {m.name for m in offered if m.agent in agents} == (expected if enabled else set())
    # A private workshop gains no agent merely because its switch is enabled.
    assert not {"focus_agent", "theatre_agent", "writing_agent", "language_quarter_agent"} & {
        manifest.agent for manifest in offered
    }


async def test_binding_unit_is_removed_and_restored_on_the_next_turn(
    monkeypatch: pytest.MonkeyPatch, skill_manifests: list[ToolManifest]
) -> None:
    """A switch never mutates the global catalogue or caches its former verdict."""
    for spec in capabilities.CAPABILITY_SPECS.values():
        monkeypatch.setattr(settings, spec.env_flag, True)
    skill_key = capabilities.CAPABILITY_SPECS[capabilities.PlatformCapability.SKILLS].setting_key
    application = capabilities.CAPABILITY_SPECS[capabilities.PlatformCapability.APPLICATION_TOOLS]
    monkeypatch.setattr(settings, application.env_flag, False)
    manifests = [*skill_manifests, local_query_engine_catalogue_manifest]
    registry = _registry(manifests)
    enabled_names = {m.name for m in manifests} - set(application.tools)
    previous: list[tuple[list[ToolManifest], list[str]]] = []
    for enabled in (True, False, True):
        switches = {
            spec.setting_key: enabled if spec.setting_key == skill_key else True
            for spec in capabilities.CAPABILITY_SPECS.values()
        }
        monkeypatch.setattr(capabilities, "read_settings", AsyncMock(return_value=switches))
        offered = await build_turn_catalogue(registry, UUID(int=1), frozenset())
        token = request_tool_manifests_ctx.set(offered)
        try:
            assert {m.name for m in get_request_tool_manifests()} == (
                enabled_names if enabled else {local_query_engine_catalogue_manifest.name}
            )
        finally:
            request_tool_manifests_ctx.reset(token)
        for snapshot, names in previous:
            assert [m.name for m in snapshot] == names
        previous.append((offered, [m.name for m in offered]))
        assert registry.list_tool_manifests() == manifests

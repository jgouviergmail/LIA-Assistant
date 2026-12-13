"""The turn's catalogue withholds every refused tool, for every execution mode.

The request snapshot is what the pipeline planner, the ReAct loop, the
router's ranking and the initiative all read. A switched-off capability used
to be dropped by the planner's own post-filter alone, so the ReAct loop bound
its tools and ran them: the exclusion now lives where the snapshot is built.
"""

from __future__ import annotations

from collections.abc import Sequence
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.registry import AgentRegistry
from src.domains.agents.registry.catalogue import CostProfile, PermissionProfile, ToolManifest
from src.domains.agents.services.turn_catalogue import build_turn_catalogue
from src.domains.feature_switches.registry import PlatformCapability

pytestmark = pytest.mark.unit


def _registry(manifests: Sequence[ToolManifest]) -> AgentRegistry:
    """Keep the real all-tools and per-agent inventory contracts."""
    registry = AgentRegistry()
    for manifest in manifests:
        registry.register_tool_manifest(manifest)
    return registry


def _manifest(name: str, agent: str = "test_agent") -> ToolManifest:
    """Real manifests survive the request's copy and all policy readers."""
    return ToolManifest(
        name=name,
        agent=agent,
        description=f"{name} under test",
        parameters=[],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )


async def test_a_switched_off_capability_and_an_unconnected_provider_are_both_withheld() -> None:
    registry = _registry(
        [
            _manifest("get_emails_tool"),
            _manifest("generate_image", "image_generation_agent"),
            _manifest("list_labels_tool"),
            _manifest("edit_image", "image_generation_agent"),
            _manifest("get_events_tool"),
        ]
    )
    with (
        patch(
            "src.domains.feature_switches.registry.disabled_capabilities",
            AsyncMock(return_value=frozenset({PlatformCapability.IMAGE_GENERATION})),
        ),
        patch(
            "src.domains.agents.tools.connector_requirements.unconnected_tool_names",
            return_value=frozenset({"list_labels_tool"}),
        ),
    ):
        offered = await build_turn_catalogue(registry, uuid4(), frozenset({"google_calendar"}))

    assert [manifest.name for manifest in offered] == ["get_emails_tool", "get_events_tool"]


async def test_a_source_nobody_serves_is_said_on_the_turn_s_copy_only() -> None:
    """The planner reads which category holds nothing for this account; the
    registry's manifest is every account's, so it is never the one annotated."""
    from src.domains.agents.tasks.catalogue_manifests import get_tasks_catalogue_manifest

    with (
        patch(
            "src.domains.feature_switches.registry.disabled_capabilities",
            AsyncMock(return_value=frozenset()),
        ),
        patch(
            "src.domains.agents.tools.connector_requirements.unserved_category_tools",
            return_value={"get_tasks_tool": "tasks"},
        ),
    ):
        offered = await build_turn_catalogue(
            _registry([get_tasks_catalogue_manifest]), uuid4(), frozenset()
        )

    assert [manifest.name for manifest in offered] == ["get_tasks_tool"]
    assert offered[0].unserved_category == "tasks"
    assert get_tasks_catalogue_manifest.unserved_category is None


async def test_every_capability_on_offers_the_whole_catalogue() -> None:
    registry = _registry([_manifest("get_emails_tool"), _manifest("generate_image")])
    with patch(
        "src.domains.feature_switches.registry.disabled_capabilities",
        AsyncMock(return_value=frozenset()),
    ):
        offered = await build_turn_catalogue(registry, uuid4(), None)

    assert [manifest.name for manifest in offered] == ["get_emails_tool", "generate_image"]


_ADMIN_GATE = "src.domains.agents.tools.admin_gate.user_is_superuser"


def _admin_family() -> AgentRegistry:
    """A neutral tool beside the two families a domain declares admin-only."""
    return _registry(
        [
            _manifest("alpha_tool"),
            _manifest("claude_server_inspect_tool", "devops_agent"),
            _manifest("get_platform_incidents_tool", "devops_diagnostics_agent"),
        ]
    )


async def test_an_admin_only_tool_is_withheld_from_an_ordinary_account() -> None:
    """The domain declared ``requires_admin`` and nothing read it: the tool was
    offered to every account's planner and refused at the call."""
    with (
        patch(
            "src.domains.feature_switches.registry.disabled_capabilities",
            AsyncMock(return_value=frozenset()),
        ),
        patch(_ADMIN_GATE, AsyncMock(return_value=False)),
    ):
        offered = await build_turn_catalogue(_admin_family(), uuid4(), None)

    assert [manifest.name for manifest in offered] == ["alpha_tool"]


async def test_an_administrator_is_offered_the_admin_only_tools() -> None:
    with (
        patch(
            "src.domains.feature_switches.registry.disabled_capabilities",
            AsyncMock(return_value=frozenset()),
        ),
        patch(_ADMIN_GATE, AsyncMock(return_value=True)),
    ):
        offered = await build_turn_catalogue(_admin_family(), uuid4(), None)

    assert [manifest.name for manifest in offered] == [
        "alpha_tool",
        "claude_server_inspect_tool",
        "get_platform_incidents_tool",
    ]


async def test_a_catalogue_with_no_admin_only_tool_asks_nothing_about_the_account() -> None:
    """An instance that mounts neither family pays no read per turn."""
    asked = AsyncMock(return_value=False)
    with (
        patch(
            "src.domains.feature_switches.registry.disabled_capabilities",
            AsyncMock(return_value=frozenset()),
        ),
        patch(_ADMIN_GATE, asked),
    ):
        offered = await build_turn_catalogue(_registry([_manifest("alpha_tool")]), uuid4(), None)

    assert [manifest.name for manifest in offered] == ["alpha_tool"]
    asked.assert_not_awaited()

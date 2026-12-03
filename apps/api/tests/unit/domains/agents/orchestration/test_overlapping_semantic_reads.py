"""A response published after an effect can still contain a pre-effect snapshot."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.tools import StructuredTool

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.data_registry.models import RegistryItem, RegistryItemMeta, RegistryItemType
from src.domains.agents.effects.invocation import invoke_authorized
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.places.catalogue_manifests import get_current_location_catalogue_manifest
from src.domains.agents.semantic import plan_proof_scope as proof_scope_module
from src.domains.agents.semantic.plan_proof_scope import plan_proof_config, plan_proof_scope
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.semantic.value_bindings import parse_source_observations
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.tool_registry import _install_effect_gate
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("ordering", ["before", "during", "after"])
@pytest.mark.parametrize("clock_mode", ["normal", "frozen", "backward"])
async def test_read_freshness_is_its_execution_window_not_its_publication_time(
    monkeypatch: pytest.MonkeyPatch, ordering: str, clock_mode: str
) -> None:
    started, release = asyncio.Event(), asyncio.Event()
    effect_started, effect_release = asyncio.Event(), asyncio.Event()
    published: list[datetime] = []
    instant = datetime.now(UTC)
    clock_calls: list[None] = []

    class ControlledClock:
        @staticmethod
        def now(zone: object) -> datetime:
            clock_calls.append(None)
            return instant - timedelta(seconds=len(clock_calls) if clock_mode == "backward" else 0)

    if clock_mode != "normal":
        monkeypatch.setattr(proof_scope_module, "datetime", ControlledClock)

    async def read() -> UnifiedToolOutput:
        started.set()
        await release.wait()
        item = RegistryItem(
            id="location_before_effect",
            type=RegistryItemType.LOCATION,
            payload={"locality": "Nancy"},
            meta=RegistryItemMeta(
                source="geocoding",
                domain="locations",
                tool_name="get_current_location_tool",
                timestamp=datetime.now(UTC),
            ),
        )
        published.append(item.meta.timestamp)
        return UnifiedToolOutput.data_success(
            message="Old snapshot returned late", registry_updates={item.id: item}
        )

    async def act() -> None:
        effect_started.set()
        await effect_release.wait()

    tool = StructuredTool.from_function(
        coroutine=read, name="get_current_location_tool", description="Fixture"
    )
    _install_effect_gate(tool)
    registry = MagicMock()
    registry.get_tool.return_value = tool
    config = plan_proof_config({"metadata": {"user_id": "00000000-0000-0000-0000-000000000001"}})
    token = request_tool_manifests_ctx.set(
        [get_current_location_catalogue_manifest, get_current_weather_catalogue_manifest]
    )

    async def act_in_owner_scope() -> None:
        with plan_proof_scope(config):
            await invoke_authorized("draft:email", "confirm", act)

    try:
        with patch.object(pe.ToolRegistry, "get_instance", return_value=registry):
            effect = None
            if ordering in {"during", "after"}:
                effect = asyncio.create_task(act_in_owner_scope())
                await effect_started.wait()
                if ordering == "after":
                    effect_release.set()
                    await effect
            pending = asyncio.create_task(
                pe._execute_tool(
                    tool.name, {}, config, None, manifest=get_current_location_catalogue_manifest
                )
            )
            await started.wait()
            try:
                if ordering == "before":
                    effect = asyncio.create_task(act_in_owner_scope())
                    await effect_started.wait()
                effect_release.set()
                assert effect is not None
                await effect
            finally:
                release.set()
            result = await pending
        items = result.registry_updates or {}
        evidence = config_with_registry_bindings(
            config, items, "get_current_weather_tool", {"location": "Nancy"}
        )
        sources = parse_source_observations(
            evidence["configurable"]["semantic_source_observations"]
        )
        assert sources
        assert all(source.status == "present" for source in sources.values()) is (
            ordering == "after"
        )
        assert items["location_before_effect"]["meta"]["timestamp"] == published[
            0
        ].isoformat().replace("+00:00", "Z")
    finally:
        request_tool_manifests_ctx.reset(token)

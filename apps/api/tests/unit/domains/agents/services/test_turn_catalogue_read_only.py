"""A ``read`` key's turn is offered every native tool that changes nothing, and nothing else."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from uuid import uuid4

import pytest

from src.core.access_levels import AccessLevel
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import ACTING_POLICIES, ToolManifest
from src.domains.agents.services import turn_catalogue
from src.domains.agents.services.turn_catalogue import is_offerable_read_only

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def manifests() -> Iterator[list[ToolManifest]]:
    """The real catalogue: a filter proven on doubles proves the doubles."""
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue
    from src.domains.agents.tools import tool_registry

    tool_registry.ensure_tools_loaded()
    registry = AgentRegistry()
    initialize_catalogue(registry)
    yield registry.list_tool_manifests()


def test_a_read_key_is_offered_reads_and_no_act(manifests: list[ToolManifest]) -> None:
    offered = [m for m in manifests if is_offerable_read_only(m)]
    withheld = {m.name for m in manifests} - {m.name for m in offered}

    assert offered and withheld
    assert all(m.mutation_policy not in ACTING_POLICIES for m in offered)
    assert {"send_email_tool", "run_python_tool"} <= withheld
    assert any(m.mutation_policy is None for m in offered)  # the search tools stay
    assert any(m.mutation_policy == "read" for m in offered)


def test_a_third_party_tool_is_never_offered_to_a_read_key(
    manifests: list[ToolManifest],
) -> None:
    reading = next(m for m in manifests if m.mutation_policy == "read")
    third_party = replace(reading, name=f"mcp_server_{reading.name}")

    assert is_offerable_read_only(reading)
    assert not is_offerable_read_only(third_party)


async def test_the_filter_applies_last_and_only_to_a_read_key(
    manifests: list[ToolManifest], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unchanged(tools: list[ToolManifest], *_: object) -> list[ToolManifest]:
        return list(tools)

    monkeypatch.setattr("src.core.context.build_request_tool_manifests", lambda _: manifests)
    monkeypatch.setattr(
        "src.domains.agents.services.planner_capability_filter.without_disabled_capability_tools",
        unchanged,
    )
    monkeypatch.setattr("src.domains.agents.tools.admin_gate.without_admin_only_tools", unchanged)
    monkeypatch.setattr(
        "src.domains.agents.tools.connector_requirements.without_unconnected_tools",
        lambda tools, _: list(tools),
    )
    monkeypatch.setattr(
        "src.domains.agents.tools.connector_requirements.unserved_category_tools", lambda _: {}
    )
    monkeypatch.setattr(turn_catalogue, "without_unconsented_sms", unchanged)
    monkeypatch.setattr(turn_catalogue, "without_unanalysed_inbox", unchanged)
    monkeypatch.setattr(
        "src.domains.agents.application.discovery.filter_application_manifests", unchanged
    )
    registry = AgentRegistry()

    every = await turn_catalogue.build_turn_catalogue(registry, uuid4(), None)
    results: dict[AccessLevel, list[str]] = {}
    for level in AccessLevel:
        token = external_access_ctx.set(
            ExternalAccessContext(uuid4(), "personal_key", level, concise=False)
        )
        try:
            built = await turn_catalogue.build_turn_catalogue(registry, uuid4(), None)
        finally:
            external_access_ctx.reset(token)
        results[level] = [m.name for m in built]

    assert results[AccessLevel.STANDARD] == results[AccessLevel.FULL] == [m.name for m in every]
    assert results[AccessLevel.READ] == [m.name for m in every if is_offerable_read_only(m)]
    assert len(results[AccessLevel.READ]) < len(every)

    # A work that may only read (a proactive work, no key behind it) asks the same filter.
    working = await turn_catalogue.build_turn_catalogue(registry, uuid4(), None, read_only=True)
    assert [m.name for m in working] == results[AccessLevel.READ]

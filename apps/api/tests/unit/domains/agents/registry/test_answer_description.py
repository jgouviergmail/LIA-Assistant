"""Whether a plan can name a field of a tool's answer (ADR-390 amendment 2026-12-12).

A pipeline plan passes a FIELD of an earlier step's answer, and a field must be declared to
be named: a native tool declares its outputs, an MCP server its ``outputSchema`` (or its
platform declares it). A server declaring none — every Composio tool measured on
2026-12-12, YouTube included — leaves the planner guessing: it put a channel's NAME where
its id went and answered « no video ». One predicate, read on the turn's catalogue, the same
whichever server it is: the person's own, a platform's or the instance's.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.registry.catalogue import (
    CostProfile,
    OutputFieldSchema,
    PermissionProfile,
    ToolManifest,
    describes_its_answer,
    undescribed_domains,
)
from src.infrastructure.mcp.registration import (
    build_mcp_react_task_manifest,
    build_mcp_tool_manifest,
)

pytestmark = pytest.mark.unit


def _mcp(output_schema: dict[str, Any] | None, *, agent: str = "mcp_videos_agent") -> ToolManifest:
    return build_mcp_tool_manifest(
        adapter_name="mcp_user_abcd1234_SEARCH_VIDEOS",
        agent_name=agent,
        tool_name="SEARCH_VIDEOS",
        description="Search videos",
        input_schema={"type": "object", "properties": {"q": {"type": "string"}}},
        semantic_keywords=[],
        hitl_required=False,
        output_schema=output_schema,
        mcp_origin="user",
        mcp_server_key="00000000-0000-0000-0000-000000000007",
    )


def _native() -> ToolManifest:
    return ToolManifest(
        name="get_events_tool",
        agent="event_agent",
        description="Read events.",
        parameters=[],
        outputs=[OutputFieldSchema(path="events[].id", type="string", description="Event id")],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )


class TestWhetherAToolDescribesItsAnswer:
    def test_a_native_tool_does(self) -> None:
        assert describes_its_answer(_native())

    def test_an_mcp_tool_whose_server_declares_no_schema_does_not(self) -> None:
        assert not describes_its_answer(_mcp(None))

    def test_a_declared_schema_with_fields_does(self) -> None:
        schema = {"type": "object", "properties": {"items": {"type": "array"}}}

        assert describes_its_answer(_mcp(schema))

    def test_a_declared_schema_naming_no_field_does_not(self) -> None:
        assert not describes_its_answer(_mcp({"type": "object"}))

    def test_a_task_that_drives_its_server_itself_does(self) -> None:
        """An iterative server's task reads its own answers step by step: one plan step."""
        task = build_mcp_react_task_manifest(
            tool_name="mcp_user_abcd1234_task",
            agent_name="mcp_videos_agent",
            server_name="Videos",
            description="Videos",
            parameters=[],
            semantic_keywords=[],
            mcp_origin="user",
        )

        assert describes_its_answer(task)


class TestTheDomainsWhoseAnswersNoDeclarationDescribes:
    def test_a_domain_with_one_such_tool_is_one(self) -> None:
        described = _mcp({"type": "object", "properties": {"id": {"type": "string"}}})
        manifests = [_native(), described, _mcp(None, agent="mcp_feeds_agent")]

        assert undescribed_domains(manifests) == frozenset({"mcp_feeds"})

    def test_a_catalogue_that_describes_everything_has_none(self) -> None:
        assert undescribed_domains([_native()]) == frozenset()


class TestAPlatformsDeclarationDescribesItsTools:
    """A platform's server registered as a run registers it: the tools its platform
    describes are described, the others are not (AllTrails and YouTube, 2026-12-12)."""

    @pytest.mark.parametrize(
        ("answers", "described"),
        [
            ({"SEARCH": {"type": "object", "properties": {"items": {"type": "array"}}}}, True),
            ({}, False),
        ],
        ids=["declared", "undeclared"],
    )
    def test_the_registered_manifest_reads_it(
        self, answers: dict[str, Any], described: bool
    ) -> None:
        from unittest.mock import MagicMock
        from uuid import UUID, uuid4

        from src.core.context import UserMCPToolsContext
        from src.infrastructure.mcp import user_context
        from src.infrastructure.mcp.user_pool import PoolEntry

        server = MagicMock(user_id=uuid4(), managed_by="composio", auth_type="managed")
        server.id = UUID(int=9)
        server.name = "Feeds"
        server.url = "https://mcp.example.test/feeds"
        server.timeout_seconds = 30
        server.hitl_required = False
        server.domain_description = "Feeds"
        server.managed_state = {"answers": answers}
        entry = PoolEntry(
            user_id=server.user_id,
            server_id=server.id,
            last_used=0,
            tools=[{"name": "SEARCH", "description": "Search", "input_schema": {}}],
        )
        ctx = UserMCPToolsContext(server_domains={"Feeds": "mcp_feeds"})

        user_context._register_user_standard_server(
            server, entry, server.user_id, ctx, False, {}, "mcp_feeds"
        )

        (manifest,) = ctx.tool_manifests
        assert describes_its_answer(manifest) is described


class TestTheRouterReadsItOnTheTurnsCatalogue:
    """The judgement says « direct »: only the catalogue can send these turns to the loop."""

    @pytest.mark.parametrize(
        ("schema", "engine"),
        [(None, "react"), ({"type": "object", "properties": {"id": {}}}, "pipeline")],
        ids=["undescribed", "described"],
    )
    async def test_an_auto_turn_runs_where_its_sources_answers_can_be_read(
        self, monkeypatch: pytest.MonkeyPatch, schema: dict[str, Any] | None, engine: str
    ) -> None:
        import asyncio

        from src.core.context import request_tool_manifests_ctx
        from src.domains.agents.nodes import router_node_v3
        from src.domains.agents.services.engine_resolution import EngineReason

        async def _direct() -> EngineReason:
            return EngineReason.DIRECT

        monkeypatch.setattr(router_node_v3, "_requested_execution_mode", lambda: "auto")
        monkeypatch.setattr(router_node_v3, "runtime_context_if_running", lambda: None)
        monkeypatch.setattr(router_node_v3.settings, "react_agent_enabled", True)
        intelligence = QueryIntelligence(
            original_query="q",
            english_query="q",
            immediate_intent="search",
            immediate_confidence=0.9,
            user_goal=UserGoal.FIND_INFORMATION,
            goal_reasoning="",
            domains=["mcp_videos"],
            route_to="planner",
        )
        judgement = asyncio.create_task(_direct())
        token = request_tool_manifests_ctx.set([_mcp(schema)])
        try:
            settled = await router_node_v3._settle_turn_engine(intelligence, judgement)
        finally:
            request_tool_manifests_ctx.reset(token)
            await judgement

        assert settled == engine

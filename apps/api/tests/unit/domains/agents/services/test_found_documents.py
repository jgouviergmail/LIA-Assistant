"""A turn that builds something is offered the documents its own retrieval found (ADR-428).

Measured 2026-12-24, a real Pipeline turn: « make a page with every movement of the current
account for the first quarter, that I can filter by label » was analysed as a page and nothing
else. The person's statements had been found, for that very message, by the retrieval that
runs beside the analysis, but nothing told the plan: it was one page made from no data. Asked
again, the analysis named the documents and the page held every movement. What a plan is
offered must not hang on that draw.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import fields
from unittest.mock import AsyncMock

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.documents.dataset_manifest import DOCUMENT_DATASET_ID
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.services import found_documents
from src.domains.agents.services.found_documents import document_builders, with_found_documents
from src.domains.agents.services.response_context import ResponseContextBundle

pytestmark = pytest.mark.unit

PASSAGES = "<passages of the person's documents, with what they cover>"


@pytest.fixture(scope="module")
def manifests() -> list[ToolManifest]:
    """The production catalogue, loaded exactly as the lifespan loads it."""
    registry = AgentRegistry()
    initialize_catalogue(registry)
    return registry.list_tool_manifests()


@pytest.fixture(autouse=True)
def _offered(manifests: list[ToolManifest]) -> Iterator[None]:
    """What this turn may offer: everything."""
    token = request_tool_manifests_ctx.set(manifests)
    yield
    request_tool_manifests_ctx.reset(token)


@pytest.fixture
def bundle(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """The turn's prefetched context: the retrieval found documents."""
    peek = AsyncMock(return_value=ResponseContextBundle(rag_context=PASSAGES))
    monkeypatch.setattr(found_documents, "peek_response_context", peek)
    return peek


def _turn(*domains: str, route_to: str = "planner") -> QueryIntelligence:
    return QueryIntelligence(
        original_query="q",
        english_query="q",
        immediate_intent="create",
        immediate_confidence=0.9,
        user_goal=UserGoal.TAKE_ACTION,
        goal_reasoning="",
        domains=list(domains),
        primary_domain=domains[0] if domains else "general",
        route_to=route_to,
    )


class TestWhatIsBuiltOnDocuments:
    def test_the_builders_are_the_domains_whose_tool_takes_a_dataset_of_documents(
        self, manifests: list[ToolManifest]
    ) -> None:
        # Read from the declarations, never listed here by the code: a new artefact that
        # declares the parameter is one of them without a line to add.
        assert document_builders(manifests) == {"interactive_page", "document_generation"}

    def test_the_domain_that_makes_the_dataset_is_not_built_on_it(
        self, manifests: list[ToolManifest]
    ) -> None:
        # The transcription takes a dataset too, to add documents to it.
        assert "document" not in document_builders(manifests)

    def test_the_type_of_the_parameter_decides_never_its_name(self) -> None:
        def tool(agent: str, name: str, semantic_type: str | None) -> ToolManifest:
            return ToolManifest(
                name=f"{agent}_tool",
                agent=f"{agent}_agent",
                description="An artefact",
                parameters=[
                    ParameterSchema(name, "string", False, "Data", semantic_type=semantic_type)
                ],
                outputs=[],
                cost=CostProfile(),
                permissions=PermissionProfile(),
            )

        slides = tool("slides", "rows", DOCUMENT_DATASET_ID)
        poster = tool("poster", "source_dataset", "Text")

        assert document_builders([slides, poster]) == {"slides"}

    def test_nothing_is_offered_nothing_is_built(self) -> None:
        assert document_builders([]) == frozenset()


class TestTheDocumentsATurnFoundJoinItsAnalysis:
    @pytest.mark.parametrize("artefact", ["interactive_page", "document_generation"])
    async def test_a_turn_that_builds_something_is_offered_them(
        self, bundle: AsyncMock, artefact: str
    ) -> None:
        turn = _turn(artefact)

        told = await with_found_documents(turn, "run-1")

        assert told.domains == [artefact, "document"]
        bundle.assert_awaited_once_with("run-1")

    async def test_the_rest_of_the_analysis_is_left_as_it_is(self, bundle: AsyncMock) -> None:
        turn = _turn("interactive_page", "email")

        told = await with_found_documents(turn, "run-1")

        assert told.domains == ["interactive_page", "email", "document"]
        for name in (f.name for f in fields(turn) if f.name != "domains"):
            assert getattr(told, name) == getattr(turn, name), name
        assert turn.domains == ["interactive_page", "email"], "the analysis given is not mutated"

    async def test_no_passage_found_adds_nothing(self, bundle: AsyncMock) -> None:
        bundle.return_value = ResponseContextBundle(rag_context=None)
        turn = _turn("interactive_page")

        assert await with_found_documents(turn, "run-1") is turn

    async def test_a_context_nobody_prefetched_adds_nothing(self, bundle: AsyncMock) -> None:
        bundle.return_value = None
        turn = _turn("interactive_page")

        assert await with_found_documents(turn, "run-1") is turn

    async def test_a_turn_already_offered_the_documents_waits_for_nothing(
        self, bundle: AsyncMock
    ) -> None:
        turn = _turn("interactive_page", "document")

        assert await with_found_documents(turn, "run-1") is turn
        bundle.assert_not_awaited()

    @pytest.mark.parametrize("domains", [("event",), ("email", "contact"), ()])
    async def test_a_turn_that_builds_nothing_waits_for_nothing(
        self, bundle: AsyncMock, domains: tuple[str, ...]
    ) -> None:
        # The answer reads the passages found itself: only what a STEP writes misses them.
        turn = _turn(*domains)

        assert await with_found_documents(turn, "run-1") is turn
        bundle.assert_not_awaited()

    async def test_a_turn_nobody_plans_waits_for_nothing(self, bundle: AsyncMock) -> None:
        turn = _turn("interactive_page", route_to="response")

        assert await with_found_documents(turn, "run-1") is turn
        bundle.assert_not_awaited()

    async def test_documents_the_turn_may_not_read_are_not_offered(
        self, bundle: AsyncMock, manifests: list[ToolManifest]
    ) -> None:
        # A domain with no tool in the turn's catalogue would send the turn to look for
        # documents it cannot open.
        readable = [m for m in manifests if m.agent != "document_agent"]
        token = request_tool_manifests_ctx.set(readable)
        try:
            turn = _turn("interactive_page")
            assert await with_found_documents(turn, "run-1") is turn
        finally:
            request_tool_manifests_ctx.reset(token)
        bundle.assert_not_awaited()

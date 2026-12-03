"""Shared fixtures for catalogue strategy tests."""

from collections.abc import Generator
from unittest.mock import MagicMock

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.registry.catalogue import (
    CostProfile,
    PermissionProfile,
    ToolCategory,
    ToolManifest,
    is_read_only_tool,
)
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService


def make_catalogue_manifest(
    name: str, agent: str = "", *, category: ToolCategory = "search"
) -> ToolManifest:
    """Use a complete synthetic contract at the real catalogue boundary."""
    manifest = ToolManifest(
        name=name,
        tool_category=category,
        agent=agent,
        description="Catalogue oracle",
        parameters=[],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )
    manifest.mutation_policy = "read" if is_read_only_tool(manifest) else "confirm"
    return manifest


def make_catalogue_intelligence(
    domains: list[str] | None = None,
    immediate_intent: str = "search",
    is_mutation_intent: bool = False,
    for_each_detected: bool = False,
) -> QueryIntelligence:
    """A real analysis record with only the requested fixture fields varied."""
    return QueryIntelligence(
        original_query="Synthetic catalogue request",
        english_query="Synthetic catalogue request",
        immediate_intent=immediate_intent,
        immediate_confidence=1.0,
        user_goal=UserGoal.FIND_INFORMATION,
        goal_reasoning="Catalogue oracle",
        domains=domains or ["contact"],
        is_mutation_intent=is_mutation_intent,
        for_each_detected=for_each_detected,
    )


@pytest.fixture(autouse=True)
def _closure_must_run(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    """A swallowed malformed fixture must not turn a catalogue test green."""
    yield
    assert not any(
        "catalogue_closure_failed" in record.getMessage() for record in caplog.get_records("call")
    )


@pytest.fixture(autouse=True)
def _reset_request_tool_manifests_ctx() -> Generator[None]:
    """Reset request_tool_manifests_ctx after each test to prevent ContextVar leaks."""
    yield
    request_tool_manifests_ctx.set(None)


def wire_placement_domain(service: MagicMock) -> None:
    """Give a mocked catalogue service the REAL ``placement_domain``.

    These tests stub ``_extract_domain`` on a MagicMock service, and
    ``placement_domain`` is built on top of it — it is precisely the rule that
    decides whether a manifest is in scope for a request (ADR-191). Letting the
    double answer that question with a MagicMock would mean the double keeps
    passing while production filtering breaks, which is the failure mode the
    "no mock bypasses the boundary under test" rule exists to prevent.

    Args:
        service: Mocked ``SmartCatalogueService`` with ``_extract_domain`` set.
    """
    service.placement_domain = lambda manifest, requested: SmartCatalogueService.placement_domain(
        service, manifest, requested
    )

"""
Unit tests for semantic dependency tool protection in NormalFilteringStrategy.

Tests coverage:
- Provider tools from semantic dependencies are protected from exclusion
- Single domain does not trigger semantic dependency protection
- Cross-domain queries protect provider tools (e.g., get_contacts_tool for email queries)
- Semantic protection works alongside domain coverage protection
- Graceful fallback when expansion service is unavailable

Target: NormalFilteringStrategy.filter() in
    domains/agents/services/catalogue/strategies/normal_filtering.py
and get_semantic_provider_tool_names() in
    domains/agents/semantic/expansion_service.py
"""

from __future__ import annotations

from dataclasses import dataclass, field
from unittest.mock import MagicMock, patch

import pytest

from src.domains.agents.analysis.query_intelligence import QueryIntelligence
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.services.catalogue.strategies.normal_filtering import (
    NormalFilteringStrategy,
)
from src.domains.agents.services.smart_catalogue_service import CatalogueMetrics, FilteredCatalogue
from tests.unit.domains.agents.services.catalogue.conftest import (
    make_catalogue_intelligence,
    make_catalogue_manifest,
    wire_placement_domain,
)

# =============================================================================
# Fixtures & Helpers
# =============================================================================


@dataclass
class MockToolFilter:
    """Minimal ToolFilter for testing."""

    domains: list[str] = field(default_factory=lambda: ["contact"])
    categories: list[str] = field(default_factory=list)
    max_tools: int = 10
    include_context_tools: bool = False


def _build_mock_service(manifests: list[ToolManifest]) -> MagicMock:
    """Build a mock SmartCatalogueService with given manifests."""
    from src.core.context import request_tool_manifests_ctx

    # Set the per-request ContextVar so get_request_tool_manifests() works in tests
    request_tool_manifests_ctx.set(manifests)

    service = MagicMock()
    service.registry.list_tool_manifests.return_value = manifests
    service._metrics = CatalogueMetrics()
    service.TOKEN_ESTIMATES = {
        "search": 200,
        "send": 250,
        "create": 250,
        "delete": 200,
        "utility": 150,
    }
    service.DOMAIN_FULL_TOKENS = {
        "contact": 5500,
        "event": 4000,
        "email": 3500,
        "route": 3000,
    }

    def extract_domain(manifest: ToolManifest) -> str:
        return manifest.agent.replace("_agent", "") if manifest.agent else "unknown"

    def manifest_to_dict(manifest: ToolManifest) -> dict[str, str]:
        return {"name": manifest.name, "description": manifest.description}

    def estimate_full_tokens(domains: list[str]) -> int:
        return sum(service.DOMAIN_FULL_TOKENS.get(d, 2000) for d in domains)

    service._extract_domain = extract_domain
    wire_placement_domain(service)
    service._manifest_to_dict = manifest_to_dict
    service._estimate_full_tokens = estimate_full_tokens
    return service


def _run_filter(
    manifests: list[ToolManifest],
    intelligence: QueryIntelligence,
    tool_scores: dict[str, float],
    semantic_providers: set[str] | None = None,
) -> FilteredCatalogue:
    """Run NormalFilteringStrategy.filter() with mocks."""
    service = _build_mock_service(manifests)
    strategy = NormalFilteringStrategy(service=service)

    tool_selection_result = {"all_scores": tool_scores}

    with (
        pytest.MonkeyPatch.context() as mp,
        patch(
            "src.domains.agents.semantic.expansion_service.get_semantic_provider_tool_names",
            return_value=semantic_providers if semantic_providers is not None else set(),
        ),
    ):
        mp.setattr(
            "src.domains.agents.services.catalogue.strategies.normal_filtering"
            ".ToolFilter.from_intelligence",
            lambda intel: MockToolFilter(
                domains=intel.domains,
                max_tools=10,
                include_context_tools=False,
            ),
        )
        result = strategy.filter(intelligence, tool_selection_result)

    return result


# =============================================================================
# Tests: Semantic dependency tool protection
# =============================================================================


class TestSemanticDepsProtection:
    """Provider tools from semantic dependencies should be protected."""

    def test_provider_tool_protected_cross_domain(self) -> None:
        """get_contacts_tool should be protected for email+contact queries."""
        manifests = [
            make_catalogue_manifest(name="send_email_tool", agent="email_agent", category="send"),
            make_catalogue_manifest(name="get_contacts_tool", agent="contact_agent"),
            make_catalogue_manifest(
                name="create_contact_tool", agent="contact_agent", category="create"
            ),
            make_catalogue_manifest(
                name="delete_contact_tool", agent="contact_agent", category="delete"
            ),
        ]
        intelligence = make_catalogue_intelligence(domains=["email", "contact"])

        # send_email high, ALL contact tools below threshold
        # Without semantic protection, domain coverage would protect create+delete (0.001)
        # but NOT get_contacts (0.000)
        tool_scores = {
            "send_email_tool": 0.846,
            "get_contacts_tool": 0.000,
            "create_contact_tool": 0.001,
            "delete_contact_tool": 0.001,
        }

        result = _run_filter(
            manifests,
            intelligence,
            tool_scores,
            semantic_providers={"get_contacts_tool"},
        )

        tool_names = [t["name"] for t in result.tools]
        assert (
            "get_contacts_tool" in tool_names
        ), "get_contacts_tool must be in catalogue for email+contact cross-domain queries"
        assert "send_email_tool" in tool_names

    def test_without_semantic_protection_provider_excluded(self) -> None:
        """Without semantic protection, get_contacts_tool would be excluded."""
        manifests = [
            make_catalogue_manifest(name="send_email_tool", agent="email_agent", category="send"),
            make_catalogue_manifest(name="get_contacts_tool", agent="contact_agent"),
            make_catalogue_manifest(
                name="create_contact_tool", agent="contact_agent", category="create"
            ),
            make_catalogue_manifest(
                name="delete_contact_tool", agent="contact_agent", category="delete"
            ),
        ]
        intelligence = make_catalogue_intelligence(domains=["email", "contact"])

        # get_contacts has lowest score → NOT in top-2 → excluded
        tool_scores = {
            "send_email_tool": 0.846,
            "get_contacts_tool": 0.000,
            "create_contact_tool": 0.001,
            "delete_contact_tool": 0.001,
        }

        result = _run_filter(
            manifests,
            intelligence,
            tool_scores,
            semantic_providers=set(),  # No semantic protection
        )

        tool_names = [t["name"] for t in result.tools]
        assert (
            "get_contacts_tool" not in tool_names
        ), "Without semantic protection, get_contacts_tool should be excluded (score 0.000)"

    def test_single_domain_no_semantic_deps(self) -> None:
        """Single domain should not trigger semantic dependency protection."""
        manifests = [
            make_catalogue_manifest(name="get_contacts_tool", agent="contact_agent"),
            make_catalogue_manifest(
                name="create_contact_tool", agent="contact_agent", category="create"
            ),
        ]
        intelligence = make_catalogue_intelligence(domains=["contact"])

        tool_scores = {
            "get_contacts_tool": 0.50,
            "create_contact_tool": 0.10,
        }

        # Single domain → get_semantic_provider_tool_names returns empty
        result = _run_filter(
            manifests,
            intelligence,
            tool_scores,
            semantic_providers=set(),
        )

        # Both included (top-2 per domain + above threshold)
        tool_names = [t["name"] for t in result.tools]
        assert "get_contacts_tool" in tool_names

    def test_route_plus_contact_protects_contacts(self) -> None:
        """Route + contact query should protect get_contacts_tool."""
        manifests = [
            make_catalogue_manifest(name="get_route_tool", agent="route_agent"),
            make_catalogue_manifest(name="get_contacts_tool", agent="contact_agent"),
            make_catalogue_manifest(
                name="create_contact_tool", agent="contact_agent", category="create"
            ),
            make_catalogue_manifest(
                name="delete_contact_tool", agent="contact_agent", category="delete"
            ),
        ]
        intelligence = make_catalogue_intelligence(domains=["route", "contact"])

        tool_scores = {
            "get_route_tool": 0.800,
            "get_contacts_tool": 0.001,
            "create_contact_tool": 0.002,
            "delete_contact_tool": 0.002,
        }

        result = _run_filter(
            manifests,
            intelligence,
            tool_scores,
            semantic_providers={"get_contacts_tool"},
        )

        tool_names = [t["name"] for t in result.tools]
        assert "get_contacts_tool" in tool_names

    def test_semantic_protection_combines_with_domain_coverage(self) -> None:
        """Semantic protection should combine with domain coverage (union)."""
        manifests = [
            make_catalogue_manifest(name="send_email_tool", agent="email_agent", category="send"),
            make_catalogue_manifest(name="reply_email_tool", agent="email_agent", category="send"),
            make_catalogue_manifest(name="get_contacts_tool", agent="contact_agent"),
            make_catalogue_manifest(
                name="create_contact_tool", agent="contact_agent", category="create"
            ),
            make_catalogue_manifest(
                name="delete_contact_tool", agent="contact_agent", category="delete"
            ),
        ]
        intelligence = make_catalogue_intelligence(domains=["email", "contact"])

        tool_scores = {
            "send_email_tool": 0.846,
            "reply_email_tool": 0.102,
            "get_contacts_tool": 0.000,
            "create_contact_tool": 0.001,
            "delete_contact_tool": 0.001,
        }

        result = _run_filter(
            manifests,
            intelligence,
            tool_scores,
            semantic_providers={"get_contacts_tool"},
        )

        tool_names = [t["name"] for t in result.tools]
        # Domain coverage: create_contact + delete_contact (top-2 for contact domain)
        # Semantic deps: get_contacts_tool (provider for email_address)
        # All three contact tools should be present
        assert "get_contacts_tool" in tool_names
        assert "send_email_tool" in tool_names

    def test_graceful_fallback_on_error(self) -> None:
        """If expansion service is unavailable, filtering should continue safely."""
        manifests = [
            make_catalogue_manifest(name="send_email_tool", agent="email_agent", category="send"),
            make_catalogue_manifest(name="get_contacts_tool", agent="contact_agent"),
        ]
        intelligence = make_catalogue_intelligence(domains=["email", "contact"])

        tool_scores = {
            "send_email_tool": 0.846,
            "get_contacts_tool": 0.000,
        }

        service = _build_mock_service(manifests)
        strategy = NormalFilteringStrategy(service=service)

        with (
            pytest.MonkeyPatch.context() as mp,
            patch(
                "src.domains.agents.semantic.expansion_service.get_semantic_provider_tool_names",
                side_effect=RuntimeError("Service unavailable"),
            ),
        ):
            mp.setattr(
                "src.domains.agents.services.catalogue.strategies.normal_filtering"
                ".ToolFilter.from_intelligence",
                lambda intel: MockToolFilter(
                    domains=intel.domains,
                    max_tools=10,
                    include_context_tools=False,
                ),
            )
            # Should NOT raise - degrades to domain-coverage-only
            result = strategy.filter(intelligence, {"all_scores": tool_scores})

        # Filtering completed successfully (no crash)
        assert result.tool_count >= 1
        # send_email_tool should be included regardless
        tool_names = [t["name"] for t in result.tools]
        assert "send_email_tool" in tool_names


# =============================================================================
# Tests: get_semantic_provider_tool_names()
# =============================================================================


class TestGetSemanticProviderToolNames:
    """Test the helper function directly."""

    def test_single_domain_returns_empty(self) -> None:
        """Single domain should return empty set."""
        from src.domains.agents.semantic.expansion_service import (
            get_semantic_provider_tool_names,
        )

        result = get_semantic_provider_tool_names(["contact"])
        assert result == set()

    def test_empty_domains_returns_empty(self) -> None:
        """Empty domains should return empty set."""
        from src.domains.agents.semantic.expansion_service import (
            get_semantic_provider_tool_names,
        )

        result = get_semantic_provider_tool_names([])
        assert result == set()

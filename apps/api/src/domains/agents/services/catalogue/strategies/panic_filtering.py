"""
Panic Filtering Strategy - Expanded catalogue for failed planning.

This strategy returns ALL tools for detected domains when normal filtering
results in planning failure. This is an anti-false-negative mechanism.

Use case:
When the planner fails with filtered catalogue, retry ONCE with expanded
catalogue to give the LLM more options for creative solutions.

Trade-off:
- More tokens (~2000 instead of ~200)
- But avoids false negatives where LLM could have been creative
- ONE TIME ONLY per request (prevents infinite loops)

Architecture:
- Creates expanded ToolFilter (all categories, higher limit)
- Seats each domain's tools through the normal strategy's door
  (``catalogue/seats.py``); delegates to NormalFilteringStrategy only when
  panic mode was already used for the request
- Marks result as panic_mode for debugging
"""

from typing import TYPE_CHECKING

from src.core.context import panic_mode_used
from src.domains.agents.analysis.query_intelligence import ToolFilter
from src.domains.agents.services.catalogue.categories import (
    catalogue_token_estimate,
    selection_category,
)
from src.domains.agents.services.catalogue.closing import close_catalogue
from src.domains.agents.services.catalogue.seats import seat_tools
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_agents import planner_catalogue_size_tools

if TYPE_CHECKING:
    from src.domains.agents.analysis.query_intelligence import QueryIntelligence
    from src.domains.agents.services.catalogue.strategies.normal_filtering import (
        NormalFilteringStrategy,
    )
    from src.domains.agents.services.smart_catalogue_service import (
        FilteredCatalogue,
        SmartCatalogueService,
    )

logger = get_logger(__name__)


def _panic_max_tools() -> int:
    """The panic catalogue cap, read fresh from settings.

    Read at CALL time, not at import: a test (or a deployment) that overrides
    the knob must be honoured by the strategy that already exists.

    Returns:
        ``planner_catalogue_panic_max_tools``, validated at boot to be at or
        above the normal cap.
    """
    from src.core.config import get_settings

    return int(get_settings().planner_catalogue_panic_max_tools)


class PanicFilteringStrategy:
    """
    Panic mode catalogue filtering strategy.

    Returns expanded catalogue when normal filtering fails.
    ONE TIME ONLY per request to prevent infinite loops.
    """

    def __init__(
        self,
        service: SmartCatalogueService,
        normal_strategy: NormalFilteringStrategy,
    ):
        """
        Initialize with service and normal strategy reference.

        Args:
            service: SmartCatalogueService instance for state management
            normal_strategy: NormalFilteringStrategy to delegate filtering to
        """
        self.service = service
        self.normal_strategy = normal_strategy

    def can_handle(
        self,
        intelligence: QueryIntelligence,
        panic_mode: bool = False,
    ) -> bool:
        """
        Check if panic filtering should be used.

        Panic filtering is used when:
        1. panic_mode is True
        2. Panic mode has NOT been used yet (one time only)

        Args:
            intelligence: QueryIntelligence with user intent
            panic_mode: Whether panic mode is requested

        Returns:
            True if panic_mode requested and not used yet, False otherwise
        """
        return panic_mode and not panic_mode_used.get()

    def filter(
        self,
        intelligence: QueryIntelligence,
        tool_selection_result: dict | None = None,
    ) -> FilteredCatalogue:
        """
        Execute panic filtering strategy.

        Returns ALL tools for detected domains with:
        - All categories included (no category filtering)
        - The panic cap (``planner_catalogue_panic_max_tools``), which boot
          validation keeps at or above the normal one
        - Context tools included
        - The normal catalogue's closure (``catalogue/closing.py``): the source
          of every required handle stays offered under the panic cap

        ONE TIME ONLY: If already used, falls back to normal filtering
        to prevent infinite loops.

        Args:
            intelligence: QueryIntelligence with user intent
            tool_selection_result: Semantic tool scores: never a threshold in
                panic mode, they only order each domain's tools under the cap

        Returns:
            FilteredCatalogue with expanded tools, marked as panic_mode
        """
        from src.domains.agents.services.smart_catalogue_service import FilteredCatalogue

        # Check if already used (infinite loop prevention)
        if panic_mode_used.get():
            logger.warning(
                "panic_mode_already_used",
                domains=intelligence.domains,
            )
            # Fall back to normal filtering
            return self.normal_strategy.filter(intelligence, tool_selection_result)

        # Mark panic mode as used (ContextVar per-request isolation)
        panic_mode_used.set(True)
        self.service._metrics.panic_mode_used = True

        logger.info(
            "panic_mode_activated",
            domains=intelligence.domains,
            original_intent=intelligence.immediate_intent,
        )

        # Create expanded filter: all categories, higher limit
        # Create temporary intelligence with expanded ToolFilter

        expanded_filter = ToolFilter(
            domains=intelligence.domains,
            categories=[],  # Empty = all categories
            max_tools=_panic_max_tools(),
            include_context_tools=True,
        )

        # Build filtered catalogue using expanded filter
        # KISS: Replicate the filtering logic from normal strategy
        # but use expanded_filter instead of building from intelligence

        from src.core.constants import EXECUTION_MODE_PIPELINE
        from src.core.context import get_request_tool_manifests, user_mcp_tools_ctx
        from src.domains.agents.registry.catalogue import manifests_for_mode

        all_manifests = manifests_for_mode(get_request_tool_manifests(), EXECUTION_MODE_PIPELINE)

        # Panic mode: force-include ALL user MCP domains for safety net
        user_ctx = user_mcp_tools_ctx.get()
        if user_ctx and user_ctx.server_domains:
            for slug in user_ctx.server_domains.values():
                if slug not in expanded_filter.domains:
                    expanded_filter.domains = [*expanded_filter.domains, slug]

        # Collect tools for expanded filter
        tools_by_domain: dict[str, list[tuple[dict, str]]] = {
            d: [] for d in expanded_filter.domains
        }
        if expanded_filter.include_context_tools:
            tools_by_domain["context"] = []

        for manifest in all_manifests:
            tool_domain = self.service.placement_domain(manifest, tools_by_domain)
            if tool_domain is None:
                continue

            # NO category filtering in panic mode (all categories allowed)
            tool_category = selection_category(manifest)

            # FIX 2026-02-06: NO threshold filtering in panic mode
            # The purpose of panic mode is to provide ALL tools when normal filtering
            # was too aggressive. Applying a threshold defeats this purpose and can
            # result in 0 tools being returned, blocking the user completely.
            # Trade-off: More tokens (~2000) but guarantees tools are available.

            tools_by_domain[tool_domain].append(
                (self.service._manifest_to_dict(manifest), tool_category)
            )

        # The expanded cap seats like the normal one: no threshold here, but each
        # domain's most relevant tool first (ADR-293 amendment 2026-11-15).
        scores = (tool_selection_result or {}).get("all_scores") or {}
        seats = seat_tools(
            tools_by_domain,
            scores,
            expanded_filter.max_tools,
            intent=intelligence.immediate_intent,
        )
        # Closed like the normal catalogue (native semantics lot 6): a retry
        # meant to widen the menu must not offer a writer without its reader.
        filtered_tools = close_catalogue(
            self.service,
            seats.tools,
            all_manifests,
            expanded_filter.domains,
            scores,
            set(),
            max_tools=expanded_filter.max_tools,
        )
        domains_included = seats.domains_included

        # Calculate token estimate
        token_estimate = catalogue_token_estimate(
            filtered_tools, all_manifests, self.service.TOKEN_ESTIMATES
        )

        # Observe panic catalogue size for Prometheus recording rules
        domains_label = "+".join(sorted(domains_included)) if domains_included else "all"
        planner_catalogue_size_tools.labels(
            filtering_applied="true", domains_loaded=domains_label
        ).observe(len(filtered_tools))

        logger.debug(
            "panic_mode_catalogue_built",
            tool_count=len(filtered_tools),
            domains=list(domains_included),
            token_estimate=token_estimate,
        )

        # Mark as panic mode in result
        return FilteredCatalogue(
            tools=filtered_tools,
            tool_count=len(filtered_tools),
            token_estimate=token_estimate,
            domains_included=list(domains_included),
            categories_included=["ALL_PANIC_MODE"],  # Marker
            is_panic_mode=True,
        )


__all__ = [
    "PanicFilteringStrategy",
]

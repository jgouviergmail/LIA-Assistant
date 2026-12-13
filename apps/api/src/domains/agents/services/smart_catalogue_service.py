"""
SmartCatalogueService - Intelligent tool catalogue filtering.

Architecture v3 - Intelligence, Autonomy, Relevance.

This service filters the tool catalogue based on query analysis,
dramatically reducing token consumption while maintaining functionality.

KEY PRINCIPLE: Inject ONLY the tools that are needed.

Token savings:
- FULL contacts catalogue: ~5500 tokens
- FILTERED (search only): ~200 tokens
- Reduction: 96%

PANIC MODE (Anti False-Negative):
If the planner fails with filtered catalogue, we can request
an expanded catalogue for a second attempt.
→ Avoids blocking creative cases the LLM could have solved.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from src.core.constants import (
    V3_CATALOGUE_DOMAIN_FULL_TOKENS,
    V3_CATALOGUE_TOKEN_ESTIMATES,
)
from src.core.context import catalogue_metrics, panic_mode_used
from src.domains.agents.analysis.query_intelligence import QueryIntelligence
from src.domains.agents.registry.input_requirements import input_requirement_metadata
from src.domains.agents.registry.schema_projection import model_schema
from src.domains.agents.registry.value_contracts import semantic_role_dict
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Container, Sequence

    from src.domains.agents.registry import AgentRegistry
    from src.domains.agents.registry.catalogue import (
        ParameterConstraint,
        ParameterSchema,
        ToolManifest,
    )

logger = get_logger(__name__)

#: The entry key saying a source holds nothing for this account (``false``): the
#: turn's catalogue found no provider for the tool's category. Named by the planner
#: prompt, which says what it means (``smart_planner_prompt.txt``).
UNSERVED_SOURCE_KEY: Final = "connected"


def _published_constraints(constraints: Sequence[ParameterConstraint]) -> dict[str, object]:
    """What the validator enforces, published to the planner (ADR-184).

    A bound the planner cannot see is a trap, not a contract: the first pattern,
    the numeric bounds, the first closed list.

    Args:
        constraints: A parameter's declared constraints.

    Returns:
        ``pattern``, ``min``, ``max`` and ``enum`` entries for those declared.
    """
    published: dict[str, object] = {}
    for constraint in constraints:
        if constraint.kind == "pattern":
            published.setdefault("pattern", constraint.value)
        elif constraint.kind in ("minimum", "maximum"):
            if isinstance(constraint.value, int | float) and not isinstance(constraint.value, bool):
                published["min" if constraint.kind == "minimum" else "max"] = constraint.value
        elif constraint.kind == "enum" and isinstance(constraint.value, list):
            published.setdefault("enum", constraint.value)
    return published


def _compact_parameter(parameter: ParameterSchema, *, mcp: bool) -> dict[str, object]:
    """One parameter as the planner reads it.

    Every description is published (ADR-184 amendment 2026-12-13): an optional
    parameter used to reach the planner as its name, type and closed list
    WITHOUT its words, and the planner chose a code from the tool's prose instead
    — 19 refused plans in 20 on a replay of a production turn, none once the
    words were published, for 5.9 % more tokens on the native catalogue.

    Args:
        parameter: A manifest parameter.
        mcp: Whether it comes from an MCP server, whose schema is published as given.

    Returns:
        The compact entry: name, type, required, then what is declared of the rest.
    """
    entry: dict[str, object] = {
        "name": parameter.name,
        "type": parameter.type,
        "required": parameter.required,
    }
    if parameter.description:
        entry["description"] = parameter.description
    if parameter.semantic_type:
        entry["semantic_type"] = parameter.semantic_type
    if parameter.semantic_role is not None:
        entry["semantic_role"] = semantic_role_dict(parameter.semantic_role)
    entry.update(_published_constraints(parameter.constraints or ()))
    if isinstance(parameter.schema, dict) and parameter.schema:
        entry["schema"] = parameter.schema if mcp else model_schema(parameter.schema)
    return entry


@dataclass
class FilteredCatalogue:
    """Filtered catalogue ready for LLM prompt injection."""

    tools: list[dict[str, Any]]
    tool_count: int
    token_estimate: int
    domains_included: list[str]
    categories_included: list[str]
    is_panic_mode: bool = False

    def to_prompt_string(self) -> str:
        """Format for LLM prompt injection (compact JSON to minimize tokens)."""
        import json

        return json.dumps(self.tools, separators=(",", ":"), ensure_ascii=False)

    def get_tool_names(self) -> list[str]:
        """Get list of tool names in catalogue."""
        return [t["name"] for t in self.tools]


@dataclass
class CatalogueMetrics:
    """Metrics for catalogue filtering."""

    original_size: int = 0
    filtered_size: int = 0
    tokens_saved: int = 0
    panic_mode_used: bool = False
    filter_reason: str = ""


class SmartCatalogueService:
    """
    Intelligent catalogue filtering service.

    KEY PRINCIPLE: Inject ONLY the tools that are needed.

    Filtering strategies:
    1. By INTENT: search → search_tools, detail → get_tools
    2. By DOMAIN: contacts, emails, etc.
    3. By CONTEXT: context tools if reference turn

    PANIC MODE (Anti False-Negative):
    If the planner fails with the filtered catalogue, we can
    request an expanded catalogue for ONE retry.
    → Avoids false negatives where filtering was too aggressive.
    → Gives LLM a chance to be creative with more tools.

    Usage:
        service = get_smart_catalogue_service()
        filtered = service.filter_for_intelligence(intelligence)
        # If planner fails:
        expanded = service.filter_for_intelligence(intelligence, panic_mode=True)
    """

    # Centralized token estimates (from constants.py)
    TOKEN_ESTIMATES = V3_CATALOGUE_TOKEN_ESTIMATES
    DOMAIN_FULL_TOKENS = V3_CATALOGUE_DOMAIN_FULL_TOKENS

    def __init__(self, registry: AgentRegistry):
        self.registry = registry

        # Strategy Pattern: Filtering strategies
        from src.domains.agents.services.catalogue.strategies import (
            NormalFilteringStrategy,
            PanicFilteringStrategy,
        )

        self.normal_strategy = NormalFilteringStrategy(service=self)
        self.panic_strategy = PanicFilteringStrategy(
            service=self,
            normal_strategy=self.normal_strategy,
        )

    @property
    def _metrics(self) -> CatalogueMetrics:
        """Metrics of the CURRENT request (task-local ContextVar).

        This service is a singleton: an instance attribute here leaked one
        request's filtering metrics into another (the planner reads
        ``get_metrics()`` after LLM awaits). Same isolation approach as
        ``panic_mode_used``; lazily creates a fresh object per task.
        """
        metrics = catalogue_metrics.get()
        if metrics is None:
            metrics = CatalogueMetrics()
            catalogue_metrics.set(metrics)
        return metrics

    @_metrics.setter
    def _metrics(self, value: CatalogueMetrics) -> None:
        catalogue_metrics.set(value)

    def filter_for_intelligence(
        self,
        intelligence: QueryIntelligence,
        panic_mode: bool = False,
        tool_selection_result: dict | None = None,
    ) -> FilteredCatalogue:
        """
        Filter catalogue based on query intelligence.

        Strategy Pattern: Delegates to NormalFilteringStrategy or PanicFilteringStrategy.

        Args:
            intelligence: Query intelligence result
            panic_mode: If True, return expanded catalogue (all tools for detected domains)
                       Used when filtered planning fails.
            tool_selection_result: Semantic tool scores from router (excludes low-scoring tools)

        Returns:
            FilteredCatalogue ready for prompt injection.
        """
        # Strategy selection: panic mode vs normal
        if self.panic_strategy.can_handle(intelligence, panic_mode):
            return self.panic_strategy.filter(intelligence, tool_selection_result)

        # Default to normal filtering
        return self.normal_strategy.filter(intelligence, tool_selection_result)

    def reset_panic_mode(self) -> None:
        """Reset panic mode flag for new request."""
        panic_mode_used.set(False)  # ContextVar per-request isolation
        self._metrics = CatalogueMetrics()

    def _extract_domain(self, manifest: ToolManifest) -> str:
        """Extract domain from tool manifest."""
        # Try agent field first
        if hasattr(manifest, "agent") and manifest.agent:
            return manifest.agent.removesuffix("_agent")

        # Fallback to name prefix
        name = manifest.name.lower()
        for domain in self.DOMAIN_FULL_TOKENS.keys():
            if name.startswith(domain) or domain in name:
                return domain

        return "unknown"

    def placement_domain(self, manifest: ToolManifest, requested: Container[str]) -> str | None:
        """Domain bucket this tool belongs to for a given request, or None.

        Both filtering strategies used to ask the same narrower question — "is
        the manifest's OWN domain among the requested ones?" — which makes a
        cross-domain tool unreachable from every domain but its home, before
        any semantic score is read (ADR-191). This is the single place that
        answers it, so the two strategies cannot drift apart.

        The home domain wins whenever it was requested, so tools keep landing
        in the bucket the domain-coverage pass expects. A tool reachable only
        through ``serves_domains`` is placed under the first requested domain
        it serves — declaration order, so the manifest decides, not dict
        iteration.

        Args:
            manifest: Tool manifest under consideration.
            requested: Domain buckets open for this request.

        Returns:
            The bucket to place the tool in, or None when it is out of scope.
        """
        home = self._extract_domain(manifest)
        if home in requested:
            return home
        for domain in manifest.serves_domains:
            if domain in requested:
                return domain
        return None

    def _manifest_to_dict(self, manifest: ToolManifest) -> dict:
        """
        Convert manifest to COMPACT dict for prompt injection.

        TOKEN OPTIMIZATION (2026-01):
        - Old format: ~900 tokens per tool (verbose outputs, descriptions)
        - New format: ~200 tokens per tool (compact outputs, minimal descriptions)
        - Savings: ~75% per tool

        Compact format:
        1. Parameters: name, type, required, every description and the published
           bounds (``_compact_parameter``).
        2. Outputs: Compact string format "path:type" or "path:type:semantic_type"
        3. No reference_examples (redundant with outputs paths)
        """
        compact_params = [
            _compact_parameter(parameter, mcp=manifest.mcp_origin is not None)
            for parameter in manifest.parameters
        ]

        # Get result_key for $steps references
        # Priority: manifest.context_key (actual data key) > domain taxonomy
        # This handles tools like get_current_location_tool where:
        # - domain = "place" (from place_agent) → taxonomy result_key = "places"
        # - But actual data is under context_key = "locations"
        from src.domains.agents.registry.domain_taxonomy import get_result_key

        domain = self._extract_domain(manifest)
        result_key = manifest.context_key or get_result_key(domain)

        result: dict[str, object] = {
            "name": manifest.name,
            "description": manifest.description,
            "parameters": compact_params,
            "agent": manifest.agent if hasattr(manifest, "agent") else None,
            "result_key": result_key,  # Canonical key for $steps.STEP_ID.{result_key}
        }
        result.update(input_requirement_metadata(manifest.name))
        # The turn's catalogue found no provider for this category tool's source.
        if manifest.unserved_category is not None:
            result[UNSERVED_SOURCE_KEY] = False

        # Compact outputs: "path:type" or "path:type:semantic_type" for cross-domain
        # This tells LLM what paths to reference without verbose descriptions
        if hasattr(manifest, "outputs") and manifest.outputs:
            compact_outputs = []
            for o in manifest.outputs:
                semantic = getattr(o, "semantic_type", None)
                if semantic:
                    # Cross-domain output: include semantic type for dependency detection
                    compact_outputs.append(f"{o.path}:{o.type}:{semantic}")
                else:
                    # Regular output: just path and type
                    compact_outputs.append(f"{o.path}:{o.type}")
            result["outputs"] = compact_outputs
            from src.domains.agents.services.planner.semantic_contracts import output_contracts

            result["output_contracts"] = output_contracts(manifest.outputs)

        # NOTE: reference_examples removed - LLM can infer syntax from outputs paths

        return result

    def _estimate_full_tokens(self, domains: list[str]) -> int:
        """Estimate tokens for full catalogue (for comparison)."""
        return sum(self.DOMAIN_FULL_TOKENS.get(d, 3000) for d in domains)

    def get_metrics(self) -> CatalogueMetrics:
        """Get current filtering metrics."""
        return self._metrics


# Singleton
_smart_catalogue: SmartCatalogueService | None = None


def get_smart_catalogue_service() -> SmartCatalogueService:
    """Get singleton SmartCatalogueService instance."""
    global _smart_catalogue
    if _smart_catalogue is None:
        from src.domains.agents.registry import get_global_registry

        _smart_catalogue = SmartCatalogueService(get_global_registry())
    return _smart_catalogue

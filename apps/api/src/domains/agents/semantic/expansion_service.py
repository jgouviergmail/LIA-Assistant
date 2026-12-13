"""
Semantic Expansion Service - ISO-FUNCTIONAL

Semantic expansion service that reproduces EXACTLY the historical
hardcoded behavior, but via lookup in the type registry.

Historical behavior reproduced (former hardcoded expansion in
query_analyzer_service._expand_domains_for_semantic_types):
    if has_person_reference:
        if "physical_address" in required_types:
            domains_to_add.add("contact")
        if "email_address" in required_types:
            domains_to_add.add("contact")

Phase 1 (ISO-FUNCTIONAL): Exact reproduction via registry
Phase 2 (SMART): Intelligent expansion with reasoning (Step 2)

Domain vocabulary is SINGULAR throughout (contact, place, event, route),
matching DOMAIN_REGISTRY and the ontology's source_domains.
"""

from collections.abc import Collection, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any

import structlog

from src.domains.agents.registry.semantic_schema_inventory import property_path
from src.domains.agents.registry.value_contracts import accepted_value_types
from src.domains.agents.semantic.card_entities import (
    assert_card_entities_complete,
    evidence_entity_by_domain,
)
from src.domains.agents.semantic.core_types import load_core_types
from src.domains.agents.semantic.manifest_semantics import (
    available_manifests,
    output_reference_path,
    parameter_reference,
    parameter_semantic_leaves,
    parameter_semantic_types,
)
from src.domains.agents.semantic.ontology_links import reachable_value_types
from src.domains.agents.semantic.semantic_type import is_semantic_pivot
from src.domains.agents.semantic.source_grounding import (
    chained_output_admitted,
    judged_role_parameters,
)
from src.domains.agents.semantic.type_registry import TypeRegistry, get_registry

logger = structlog.get_logger(__name__)

if TYPE_CHECKING:
    from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest


class SemanticExpansionService:
    """
    ISO-FUNCTIONAL semantic expansion service.

    Reproduces EXACTLY the current hardcoded behavior,
    but via lookup in the type registry.

    Principles:
    - Zero regression: identical behavior to current code
    - Lookup via registry instead of hardcoded conditions
    - Detailed logging for traceability
    - Support for the same use cases

    Examples:
        >>> service = SemanticExpansionService()
        >>> # Query: "directions to my brother's place"
        >>> result = await service.expand_domains_iso_functional(
        ...     domains=["route"],
        ...     has_person_reference=True,
        ...     required_semantic_types={"physical_address"},
        ...     query="route to my brother's place"
        ... )
        >>> result
        ["route", "contact"]  # contact added because it provides physical_address

        >>> # Query: "find my next 2 meetings"
        >>> result = await service.expand_domains_iso_functional(
        ...     domains=["calendar"],
        ...     has_person_reference=False,
        ...     required_semantic_types={"datetime"},
        ...     query="find my next 2 meetings"
        ... )
        >>> result
        ["calendar"]  # NO expansion (no person reference)
    """

    def __init__(self, registry: TypeRegistry | None = None) -> None:
        """
        Initialize the expansion service.

        Args:
            registry: Type registry (if None, uses the global one)
        """
        self.registry = registry if registry is not None else get_registry()

        # Ensure core types are loaded
        if len(self.registry) == 0:
            logger.info("expansion_service_init", message="Registry empty, loading core types")
            load_core_types(self.registry)

        logger.debug(
            "expansion_service_initialized",
            total_types=len(self.registry),
            message="SemanticExpansionService initialized",
        )

    async def expand_domains_iso_functional(
        self,
        domains: list[str],
        has_person_reference: bool,
        required_semantic_types: set[str],
        query: str = "",
    ) -> list[str]:
        """
        ISO-FUNCTIONAL domain expansion.

        Reproduces EXACTLY the historical behavior:
        ```python
        if has_person_reference:
            if "physical_address" in required_types:
                domains_to_add.add("contact")
            if "email_address" in required_types:
                domains_to_add.add("contact")
        ```

        But via registry lookup instead of hardcode.

        Args:
            domains: Domains already selected by the router
            has_person_reference: True if the turn carries a person reference —
                union of the memory-resolver evidence (extracted relational
                references, resolved mappings) and the analyzer LLM's
                person-typed references, computed by the caller
            required_semantic_types: Semantic types required by the tools
                                    of the selected domains
            query: Original query (for logging)

        Returns:
            List of domains (original + added)

        ISO-FUNCTIONAL behavior:
        - IF has_person_reference == False -> NO expansion
        - IF has_person_reference == True:
            - For each required type, check if "contact" provides it
            - If so, add "contact" only once

        Examples:
            >>> # Case 1: With person reference + physical_address required
            >>> await expand_domains_iso_functional(
            ...     domains=["route"],
            ...     has_person_reference=True,
            ...     required_semantic_types={"physical_address"},
            ...     query="route to my brother's place"
            ... )
            ["route", "contact"]

            >>> # Case 2: WITHOUT person reference (no expansion)
            >>> await expand_domains_iso_functional(
            ...     domains=["event"],
            ...     has_person_reference=False,
            ...     required_semantic_types={"physical_address"},
            ...     query="find my next 2 meetings"
            ... )
            ["event"]  # NO expansion

            >>> # Case 3: With person reference + email_address required
            >>> await expand_domains_iso_functional(
            ...     domains=["event"],
            ...     has_person_reference=True,
            ...     required_semantic_types={"email_address"},
            ...     query="meeting with my brother"
            ... )
            ["event", "contact"]
        """
        # Validation
        if not domains:
            logger.debug("expansion_no_domains", query=query, message="No domains to expand")
            return domains

        # ISO-FUNCTIONAL: No person reference means no expansion
        if not has_person_reference:
            logger.debug(
                "expansion_no_person_ref",
                query=query,
                domains=domains,
                message="No person reference, skipping expansion",
            )
            return domains

        # Expand only if person reference is present
        domains_to_add = []

        # For each required semantic type
        for semantic_type in required_semantic_types:
            # Lookup in the registry
            type_def = self.registry.get(semantic_type)

            if not type_def:
                logger.debug(
                    "expansion_type_not_found",
                    semantic_type=semantic_type,
                    message=f"Type '{semantic_type}' not found in registry",
                )
                continue

            # Check if "contact" provides this type
            # ISO-FUNCTIONAL: we only check "contact"
            # (current code only checks contact)
            if "contact" in type_def.source_domains:
                # Add contact if not already present
                if "contact" not in domains and "contact" not in domains_to_add:
                    domains_to_add.append("contact")

                    logger.info(
                        "semantic_expansion_iso",
                        added_domain="contact",
                        reason=f"provides {semantic_type}",
                        has_person_ref=True,
                        query_length=len(query),
                        original_domains=domains,
                        required_type=semantic_type,
                    )

        # Final result
        expanded_domains = domains + domains_to_add

        if domains_to_add:
            logger.info(
                "semantic_expansion_applied",
                original_domains=domains,
                expanded_domains=expanded_domains,
                added_domains=domains_to_add,
                query_length=len(query),
                has_person_ref=has_person_reference,
                required_types=list(required_semantic_types),
            )
        else:
            logger.debug(
                "semantic_expansion_no_change",
                domains=domains,
                query=query,
                has_person_ref=has_person_reference,
                required_types=list(required_semantic_types),
                message="No domains added",
            )

        return expanded_domains

    def get_providers_for_type(self, semantic_type: str) -> list[str]:
        """
        Return the provider domains for a semantic type.

        Args:
            semantic_type: Semantic type name

        Returns:
            List of domains providing this type

        Example:
            >>> service.get_providers_for_type("physical_address")
            ["contact", "place", "event", "route"]
            >>> service.get_providers_for_type("email_address")
            ["contact", "email", "event"]
        """
        type_def = self.registry.get(semantic_type)

        if not type_def:
            logger.warning(
                "get_providers_type_not_found",
                semantic_type=semantic_type,
                message=f"Type '{semantic_type}' not found in registry",
            )
            return []

        return list(type_def.source_domains)

    def get_types_for_domain(self, domain: str) -> set[str]:
        """
        Return the semantic types provided by a domain.

        Args:
            domain: Domain name

        Returns:
            Set of type names provided by this domain

        Example:
            >>> service.get_types_for_domain("contact")
            {"email_address", "phone_number", "person_name", "physical_address", "contact_id"}
        """
        return self.registry.get_by_domain(domain)

    def validate_expansion_logic(self) -> dict[str, object]:
        """
        Validate that the ISO-FUNCTIONAL expansion logic is correct.

        Checks that:
        - "contacts" properly provides "email_address" and "physical_address"
        - Explicit types exist in the registry
        - Hierarchy is consistent

        Returns:
            Validation dictionary with any errors
        """
        errors = []

        # Verify that all 5 explicit types exist
        explicit_types = [
            "email_address",
            "physical_address",
            "phone_number",
            "person_name",
            "coordinate",
        ]

        for type_name in explicit_types:
            if type_name not in self.registry:
                errors.append(f"Explicit type '{type_name}' not found in registry")

        # Verify that contact provides email_address and physical_address
        # (required for ISO-FUNCTIONAL behavior)
        email_providers = self.get_providers_for_type("email_address")
        if "contact" not in email_providers:
            errors.append(
                "ISO-FUNCTIONAL requirement violated: " "'contact' must provide 'email_address'"
            )

        address_providers = self.get_providers_for_type("physical_address")
        if "contact" not in address_providers:
            errors.append(
                "ISO-FUNCTIONAL requirement violated: " "'contact' must provide 'physical_address'"
            )

        # Validate hierarchy
        hierarchy_errors = self.registry.validate_hierarchy()
        errors.extend(hierarchy_errors)

        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "registry_stats": self.registry.get_stats(),
        }

    async def expand_domains_evidence_driven(
        self,
        domains: list[str],
        evidence_entities: set[str],
        required_semantic_types: set[str],
        max_added_domains: int,
        query: str = "",
    ) -> list[str]:
        """
        EVIDENCE-DRIVEN domain expansion (generalizes the person→contact case).

        For each evidence entity type (a person referenced this turn → Contact,
        a referenced calendar event → CalendarEvent, a referenced place →
        Place), when a semantic type REQUIRED by the selected domains' tools
        appears in the entity's ontology ``properties``, the entity's
        ``source_domains`` are added — the domain that materializes the
        referenced entity can provide the missing value.

        The entity anchoring is what prevents blind expansion: "what's the
        weather tomorrow?" requires physical_address too, but with no referenced
        entity nothing is added. Replaces the never-wired
        ``expand_domains_semantic`` (threshold-based, expanded via the
        required type's providers with no evidence anchor).

        Args:
            domains: Domains already selected by the router
            evidence_entities: Ontology entity-type names referenced this turn
                (see EVIDENCE_ENTITY_TYPE_BY_DOMAIN and the caller's person
                evidence), e.g. {"Contact", "CalendarEvent"}
            required_semantic_types: Semantic types required by the tools
                of the selected domains
            max_added_domains: Hard cap on added domains (planner catalogue
                and prompt grow with each domain)
            query: Original query (for logging)

        Returns:
            List of domains (original + added providers, capped, deterministic
            order: entities and providers iterated in sorted/ontology order)

        Example:
            >>> # "how do I get to my brother's?" → route requires
            >>> # physical_address; person evidence → Contact
            >>> await service.expand_domains_evidence_driven(
            ...     domains=["route"],
            ...     evidence_entities={"Contact"},
            ...     required_semantic_types={"physical_address"},
            ...     max_added_domains=3,
            ... )
            ["route", "contact"]
        """
        if not domains or not evidence_entities or not required_semantic_types:
            return domains

        added_domains: list[str] = []

        for entity_type in sorted(evidence_entities):
            type_def = self.registry.get(entity_type)
            if not type_def or not type_def.properties:
                logger.debug(
                    "evidence_expansion_entity_unusable",
                    entity=entity_type,
                    found=type_def is not None,
                )
                continue

            # Through nested classes: a contact provides the locality of its postal address.
            provided_types = reachable_value_types(self.registry, entity_type)
            matched_types = sorted(required_semantic_types & provided_types)
            if not matched_types:
                continue

            for provider in type_def.source_domains:
                if provider in domains or provider in added_domains:
                    continue
                if len(added_domains) >= max_added_domains:
                    logger.warning(
                        "evidence_expansion_cap_reached",
                        cap=max_added_domains,
                        dropped_provider=provider,
                        entity=entity_type,
                    )
                    break
                added_domains.append(provider)

                from src.infrastructure.observability.metrics_agents import (
                    semantic_expansion_total,
                )

                semantic_expansion_total.labels(
                    evidence_entity=entity_type,
                    added_domain=provider,
                ).inc()
                logger.info(
                    "evidence_expansion_added",
                    added_domain=provider,
                    evidence_entity=entity_type,
                    matched_types=matched_types,
                    query_length=len(query),
                )

        expanded_domains = domains + added_domains
        if added_domains:
            logger.info(
                "evidence_expansion_applied",
                original_domains=domains,
                expanded_domains=expanded_domains,
                added_domains=added_domains,
                evidence_entities=sorted(evidence_entities),
                required_types=sorted(required_semantic_types),
                query_length=len(query),
            )
        return expanded_domains


# =============================================================================
# EVIDENCE ENTITY TYPES (evidence-driven expansion)
# =============================================================================

# Evidence domain (singular vocabulary, matching ContextReferenceOutput.
# reference_domain and DOMAIN_REGISTRY) → ontology entity type whose relations
# drive evidence-driven expansion. DERIVED from the one card → entity table
# (`card_entities.CARD_ENTITIES`, ADR-335 amendment 2026-12-06): declare a new
# evidence kind there; completeness is asserted at boot.
EVIDENCE_ENTITY_TYPE_BY_DOMAIN: dict[str, str] = evidence_entity_by_domain()

# Entity type for person-reference evidence (memory resolver / analyzer LLM).
PERSON_EVIDENCE_ENTITY = "Contact"


def assert_evidence_entity_types_complete() -> None:
    """Boot-time completeness assert for evidence-driven expansion (ADR-085).

    The card → entity table must declare every card kind, each entity must exist
    in the ontology with ``properties`` (what it provides) and each evidence entity
    ``source_domains`` (which domain materializes it); the person evidence entity
    must be one of them. A silently missing entry would disable expansion for that
    evidence kind invisibly — the app refuses to boot instead.

    Raises:
        RuntimeError: With the full list of inconsistencies found.
    """
    assert_card_entities_complete(get_expansion_service().registry)
    if PERSON_EVIDENCE_ENTITY not in EVIDENCE_ENTITY_TYPE_BY_DOMAIN.values():
        raise RuntimeError(
            "Evidence entity registry incomplete: "
            f"PERSON_EVIDENCE_ENTITY '{PERSON_EVIDENCE_ENTITY}' missing from evidence mapping"
        )


# Singleton global service
_global_expansion_service: SemanticExpansionService | None = None


def get_expansion_service() -> SemanticExpansionService:
    """
    Retrieve the global expansion service instance.

    Singleton pattern for a single shared service.

    Returns:
        Global SemanticExpansionService instance
    """
    global _global_expansion_service
    if _global_expansion_service is None:
        _global_expansion_service = SemanticExpansionService()
        logger.info(
            "global_expansion_service_created",
            message="Global SemanticExpansionService instance created",
        )
    return _global_expansion_service


def reset_expansion_service() -> None:
    """
    Reset the global expansion service.

    Useful for unit tests.
    """
    global _global_expansion_service
    _global_expansion_service = None
    logger.debug(
        "global_expansion_service_reset",
        message="Global SemanticExpansionService reset",
    )


def _get_output_paths_by_semantic_type(
    semantic_type: str,
    domains: list[str],
    max_paths: int = 2,
    manifests: list[ToolManifest] | None = None,
    *,
    consumers: Sequence[ParameterSchema] = (),
) -> list[tuple[str, str]]:
    """
    Find output paths in catalogue manifests that provide a given semantic_type.

    This helper scans tool manifests for outputs matching the semantic_type,
    returning actionable Jinja2-compatible paths. A path the guard would refuse
    for one of ``consumers`` is never an example (ADR-335, 2026-12-06).

    Args:
        semantic_type: The semantic type to search for (e.g., "email_address")
        domains: List of domains to search in
        max_paths: Maximum paths to return per type
        manifests: The offered catalogue; the request's when None.
        consumers: Role-bearing parameters every example must be admitted for.

    Returns:
        List of tuples (tool_name, output_path) for matching outputs.
        Path uses array notation [0] instead of [].

    Example:
        >>> _get_output_paths_by_semantic_type("email_address", ["contact"])
        [("get_contacts_tool", "contacts[0].emailAddresses[0].value")]
    """
    from src.core.context import get_request_tool_manifests

    paths: list[tuple[str, str]] = []

    try:
        all_manifests = get_request_tool_manifests() if manifests is None else manifests

        for manifest in all_manifests:
            # Filter by domain - extract domain from agent name
            # Pattern: "contacts_agent" → "contacts"
            agent_domain = manifest.agent.removesuffix("_agent") if manifest.agent else ""
            if agent_domain not in domains:
                continue

            # Search outputs for matching semantic_type
            for output in manifest.outputs:
                if output.semantic_type == semantic_type and all(
                    chained_output_admitted(consumer, output, manifest) for consumer in consumers
                ):
                    # Convert array notation: contacts[] → contacts[0]
                    output_path = output_reference_path(output)
                    if output_path is None:
                        continue
                    paths.append((manifest.name, output_path))

                    if len(paths) >= max_paths:
                        return paths

    except Exception as e:
        logger.debug(
            "get_output_paths_by_semantic_type_error",
            semantic_type=semantic_type,
            domains=domains,
            error=str(e),
        )

    return paths


def collect_manifest_param_consumers(manifests: list[Any]) -> dict[str, set[str]]:
    """Index tools by the semantic types their PARAMETERS declare.

    The manifests' ``semantic_type`` annotations are the live source of truth
    for what a tool consumes: they are maintained together with the tools
    (rename-proof) and cover request-scoped tools (MCP, user tools). Callers
    union this with the ontology's editorial ``used_in_tools`` links, which
    express usage relations that no single typed parameter can capture.

    Args:
        manifests: Tool manifests (typically ``get_request_tool_manifests()``).

    Returns:
        Mapping of semantic type name → set of tool names consuming it.
    """
    consumers: dict[str, set[str]] = {}
    for manifest in manifests:
        for param in getattr(manifest, "parameters", None) or []:
            for semantic_type in parameter_semantic_types(param):
                consumers.setdefault(semantic_type, set()).add(manifest.name)
    return consumers


def collect_manifest_output_providers(manifests: list[Any]) -> dict[str, set[str]]:
    """Index the DOMAINS providing each semantic type, from manifest outputs.

    The provider counterpart of :func:`collect_manifest_param_consumers`, and
    for the same reason: the ontology's editorial ``source_domains`` is written
    by hand and drifts on every tool added. Measured 2026-07-31 across the 89
    static manifests: ~70 types carried an incomplete ``used_in_tools`` and
    several a stale ``source_domains``. Deriving both sides at the point of use
    makes that class of drift unable to degrade behaviour, without mutating the
    frozen SemanticType dataclasses or making the semantic layer import the
    manifest modules at boot.

    Args:
        manifests: Tool manifests (typically ``get_request_tool_manifests()``).

    Returns:
        Mapping of semantic type name → set of domains whose tools produce it.
    """
    providers: dict[str, set[str]] = {}
    for manifest in manifests:
        domain = (getattr(manifest, "agent", "") or "").removesuffix("_agent")
        if not domain:
            continue
        for output in getattr(manifest, "outputs", None) or []:
            semantic_type = getattr(output, "semantic_type", None)
            if semantic_type:
                providers.setdefault(semantic_type, set()).add(domain)
    return providers


def _semantic_contract_scope(
    manifests: list[ToolManifest] | None,
) -> tuple[list[ToolManifest], set[str] | None]:
    """Explicit catalogues and active requests constrain both ends of a link."""
    from src.core.context import get_request_tool_manifests, request_tool_manifests_ctx

    scoped = manifests is not None or request_tool_manifests_ctx.get() is not None
    contracts = get_request_tool_manifests() if manifests is None else manifests
    return contracts, {manifest.name for manifest in contracts} if scoped else None


def _role_consumers(
    manifests: Sequence[ToolManifest], consumer_names: Collection[str], type_name: str
) -> tuple[ParameterSchema, ...]:
    """The cited consumers' role-bearing parameters accepting ``type_name``.

    An example a line gives must be one the guard admits for each of them.

    Args:
        manifests: The offered catalogue.
        consumer_names: The tools the dependency line cites as consumers.
        type_name: The semantic type the line describes.

    Returns:
        The parameters, in catalogue order; empty when no cited consumer judges it.
    """
    return tuple(
        parameter
        for manifest, parameter, role in judged_role_parameters(manifests)
        if manifest.name in consumer_names
        and type_name in accepted_value_types(role, parameter.semantic_type)
    )


def generate_semantic_dependencies_for_prompt(
    domains: list[str],
    include_jinja2_patterns: bool = True,
    *,
    manifests: list[ToolManifest] | None = None,
    offered_consumers: Collection[str] | None = None,
) -> str:
    """
    Generate dynamic semantic dependencies section for planner prompt.

    This function creates a concise text describing cross-domain type dependencies
    for the given domains. It helps the LLM understand which tools provide
    and consume specific semantic types.

    When include_jinja2_patterns=True (default), includes concrete Jinja2 reference
    patterns that the planner can use directly for cross-domain linking.

    Args:
        domains: List of domain names (e.g., ["email", "contact"])
        include_jinja2_patterns: Whether to include Jinja2 reference examples
        manifests: Exact bound catalogue, when selection further narrows the request.
        offered_consumers: The only tools a line may cite as consumers, when the reader can
            call fewer tools than provide its values (the initiative: lot 6).

    Returns:
        Formatted string for prompt injection describing semantic dependencies.

    Example output for ["email", "contact"]:
        - email_address: provided by [contacts], used by [send_email_tool]
          → Example: $steps.get_contacts.contacts[0].emailAddresses[0].value
        - physical_address: provided by [contacts], used by [get_route_tool]
          → Example: $steps.get_contacts.contacts[0].addresses[0].formattedValue
    """
    from src.core.config import get_settings
    from src.core.constants import (
        SEMANTIC_DEPS_NO_CROSS_DOMAIN,
        SEMANTIC_DEPS_NO_DOMAINS,
        SEMANTIC_DEPS_NO_TYPES_FOUND,
    )

    settings = get_settings()

    # Check if semantic linking is enabled
    if not settings.semantic_linking_enabled:
        return SEMANTIC_DEPS_NO_CROSS_DOMAIN

    if not domains:
        logger.debug(
            "semantic_deps_no_domains",
            message="No domains provided for semantic dependencies",
        )
        return SEMANTIC_DEPS_NO_DOMAINS

    try:
        service = get_expansion_service()
        registry = service.registry

        # Consumers AND providers declared by the live tool manifests. Both are
        # derived rather than read from the ontology's hand-written links, which
        # drift on every tool added (measured 2026-07-31: ~70 types with an
        # incomplete used_in_tools). Empty outside a request lifecycle — the
        # section then degrades to the ontology-only behaviour.
        request_manifests, available_names = _semantic_contract_scope(manifests)
        manifest_consumers = collect_manifest_param_consumers(request_manifests)
        manifest_providers = collect_manifest_output_providers(request_manifests)

        # Collect all semantic types relevant to these domains
        types_by_domain: dict[str, set[str]] = {}
        for domain in domains:
            types_by_domain[domain] = registry.get_by_domain(domain)

        # Find "bridge" types - types that link domains together
        all_types: set[str] = set()
        for types in types_by_domain.values():
            all_types.update(types)

        # A type the manifests provide from an active domain belongs here even
        # when the ontology never listed that domain as a source.
        active = set(domains)
        all_types.update(
            type_name
            for type_name, provider_domains in manifest_providers.items()
            if provider_domains & active
        )

        if not all_types:
            logger.debug(
                "semantic_deps_no_types",
                domains=domains,
                message="No semantic types found for domains",
            )
            return SEMANTIC_DEPS_NO_TYPES_FOUND

        # Build dependency descriptions
        lines: list[str] = []

        # Focus on cross-domain types (provided by one domain, used by tools in another)
        for type_name in sorted(all_types):
            if not is_semantic_pivot(type_name):
                continue
            type_def = registry.get(type_name)

            # Only include types that are:
            # 1. Provided by at least one of the selected domains
            # 2. Used by tools (have consumers)
            declared_domains = (
                set(getattr(type_def, "source_domains", None) or ())
                if available_names is None
                else set()
            )
            provider_domains = declared_domains | manifest_providers.get(type_name, set())
            providers = sorted(provider_domains & active)
            consumer_names = (
                set(getattr(type_def, "used_in_tools", None) or ())
                if available_names is None
                else set()
            ) | manifest_consumers.get(type_name, set())
            if available_names is not None:
                consumer_names &= available_names
            if offered_consumers is not None:
                consumer_names &= set(offered_consumers)
            consumers = sorted(consumer_names)
            if not providers or not consumers:
                continue

            # Format: type_name: provided by [domains], used by [tools]
            providers_str = ", ".join(providers)
            tools_str = ", ".join(consumers[:3])  # Limit to 3 tools
            if len(consumers) > 3:
                tools_str += f" (+{len(consumers) - 3} more)"

            line = f"   - {type_name}: provided by [{providers_str}], used by [{tools_str}]"

            # Add Jinja2 reference examples if enabled
            if include_jinja2_patterns:
                output_paths = _get_output_paths_by_semantic_type(
                    type_name,
                    providers,  # Search in provider domains
                    max_paths=1,
                    manifests=request_manifests,
                    consumers=_role_consumers(request_manifests, consumer_names, type_name),
                )
                if output_paths:
                    tool_name, path = output_paths[0]
                    # Extract step_id from tool_name (e.g., get_contacts_tool → get_contacts)
                    step_id = tool_name.replace("_tool", "")
                    jinja2_ref = f"$steps.{step_id}.{path}"
                    line += f"\n     → Reference: {jinja2_ref}"

            lines.append(line)

        if not lines:
            logger.debug(
                "semantic_deps_no_cross_domain",
                domains=domains,
                types_count=len(all_types),
                message="No cross-domain semantic dependencies found",
            )
            return SEMANTIC_DEPS_NO_CROSS_DOMAIN

        logger.debug(
            "semantic_deps_generated",
            domains=domains,
            dependency_count=len(lines),
            include_jinja2=include_jinja2_patterns,
            message="Generated semantic dependencies for prompt",
        )
        return "\n".join(lines)

    except Exception as e:
        logger.warning(
            "semantic_deps_generation_failed",
            domains=domains,
            error=str(e),
            error_type=type(e).__name__,
            message="Failed to generate semantic dependencies, returning fallback",
        )
        return SEMANTIC_DEPS_NO_CROSS_DOMAIN


def _consumer_domains_for_manifests(manifests: list[ToolManifest]) -> dict[str, set[str]]:
    """Index each explicit semantic pivot by its actual consuming domains."""
    consumer_domains: dict[str, set[str]] = {}
    for manifest in manifests:
        for parameter in manifest.parameters:
            for type_name in parameter_semantic_types(parameter):
                if is_semantic_pivot(type_name):
                    consumer_domains.setdefault(type_name, set()).add(
                        manifest.agent.removesuffix("_agent")
                    )
    return consumer_domains


def get_semantic_provider_tool_names(domains: list[str]) -> set[str]:
    """
    Get tool names that provide cross-domain semantic types for the given domains.

    For multi-domain queries (e.g., ["email", "contact"]), identifies tools
    that PROVIDE data needed by tools in other domains.

    This is used by catalogue filtering to protect provider tools from being
    excluded by low semantic scores. Without this, a query like "send email
    to Marie" would exclude get_contacts_tool (score 0.000 for email queries)
    even though it's needed to resolve the recipient's email address.

    Args:
        domains: List of active domain names

    Returns:
        Set of tool manifest names that provide cross-domain semantic types.
        Empty set if fewer than 2 domains or on any error.

    Example:
        >>> get_semantic_provider_tool_names(["email", "contact"])
        {"get_contacts_tool"}  # Provides email_address type used by send_email_tool
    """
    if len(domains) < 2:
        return set()  # Single domain = no cross-domain dependencies

    try:
        from src.core.context import get_request_tool_manifests
        from src.domains.agents.registry.catalogue import is_read_only_tool

        active = set(domains)
        manifests = [
            manifest
            for manifest in get_request_tool_manifests()
            if manifest.agent.removesuffix("_agent") in active
        ]
        consumer_domains = _consumer_domains_for_manifests(manifests)

        # Protect real read-only sources for an available consumer in ANOTHER
        # domain. Editorial links cannot gate new native/MCP types; a mutation
        # is never a lookup, and a path count cap must never remove a provider.
        provider_tools = {
            manifest.name
            for manifest in manifests
            if is_read_only_tool(manifest)
            for output in manifest.outputs
            if output.semantic_type
            and consumer_domains.get(output.semantic_type, set())
            - {manifest.agent.removesuffix("_agent")}
        }

        if provider_tools:
            logger.debug(
                "semantic_provider_tools_resolved",
                domains=domains,
                provider_tools=sorted(provider_tools),
            )

        return provider_tools

    except Exception as e:
        logger.debug(
            "semantic_provider_tools_error",
            domains=domains,
            error=str(e),
        )
        return set()


def _step_source(
    step_id: str,
    manifests: Mapping[str, ToolManifest],
    step_tool_mapping: Mapping[str, str],
) -> ToolManifest | None:
    """Resolve a declared source, or an unambiguous legacy step name."""
    if step_id in step_tool_mapping:
        return manifests.get(step_tool_mapping[step_id])
    matches = [
        manifest
        for name, manifest in manifests.items()
        if name.removesuffix("_tool") in step_id or step_id in name.removesuffix("_tool")
    ]
    return matches[0] if len(matches) == 1 else None


def _matching_references(
    parameter: ParameterSchema,
    step_ids: list[str],
    manifests: Mapping[str, ToolManifest],
    step_tool_mapping: Mapping[str, str],
) -> Iterator[str]:
    """Read exact offered source fields in plan and manifest order.

    A field the guard would refuse for this parameter is never offered: the hint
    and the guard read the same rule (``chained_output_admitted``, ADR-335).

    Args:
        parameter: The consumer leaf a value is sought for.
        step_ids: The steps that may provide it, in plan order.
        manifests: The offered manifests, by name.
        step_tool_mapping: Each step's tool.

    Yields:
        The references the consumer may chain.
    """
    types = {kind for kind in parameter_semantic_types(parameter) if is_semantic_pivot(kind)}
    if not types:
        return
    for step_id in step_ids:
        source = _step_source(step_id, manifests, step_tool_mapping)
        if source is None:
            continue
        for output in source.outputs:
            if output.semantic_type not in types or not chained_output_admitted(
                parameter, output, source
            ):
                continue
            reference = parameter_reference(step_id, output, parameter)
            if reference is not None:
                yield reference


def _parameter_suggestions(
    parameter: ParameterSchema,
    step_ids: list[str],
    manifests: Mapping[str, ToolManifest],
    step_tool_mapping: Mapping[str, str],
    limit: int,
) -> list[str]:
    """Bound suggestions without reading later sources after the budget is spent."""
    suggestions: list[str] = []
    if limit <= 0:
        return suggestions
    for reference in _matching_references(parameter, step_ids, manifests, step_tool_mapping):
        if reference not in suggestions:
            suggestions.append(reference)
        if len(suggestions) >= limit:
            break
    return suggestions


def generate_jinja2_suggestions(
    target_tool: str,
    target_param: str,
    available_step_ids: list[str],
    max_suggestions: int = 5,
    *,
    step_tool_mapping: dict[str, str] | None = None,
) -> list[str]:
    """Suggest shape-compatible references for one exact consumer leaf.

    Args:
        target_tool: Offered tool consuming the value.
        target_param: Full parameter path, including object fields or array positions.
        available_step_ids: Earlier steps whose outputs may supply the value.
        max_suggestions: Maximum distinct suggestions; non-positive disables them.
        step_tool_mapping: Exact step-to-tool mapping. A missing entry permits only
            an unambiguous legacy name match.

    Returns:
        Ordered references, with singleton array construction explicit where needed.
    """
    if max_suggestions <= 0:
        return []
    try:
        manifests = {manifest.name: manifest for manifest in available_manifests()}
        manifest = manifests.get(target_tool)
        if manifest is None:
            return []
        for parameter in manifest.parameters:
            for leaf in parameter_semantic_leaves(parameter, partial=True):
                if leaf.path == target_param:
                    return _parameter_suggestions(
                        leaf.parameter,
                        available_step_ids,
                        manifests,
                        step_tool_mapping or {},
                        max_suggestions,
                    )
        return []
    except Exception as exc:
        logger.warning("jinja2_suggestions_failed", error_type=type(exc).__name__)
        return []


def _argument_paths(value: object, path: str = "") -> Iterator[str]:
    """Enumerate supplied nodes, including empty and null values, without changing them."""
    if path:
        yield path
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(key, str):
                yield from _argument_paths(child, property_path(path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _argument_paths(child, f"{path}[{index}]")


def _missing_parameter_leaves(
    manifest: ToolManifest, arguments: object
) -> Iterator[tuple[str, ParameterSchema]]:
    """Offer only absent leaves of the viable branch, never overwrite a chosen value."""
    if not isinstance(arguments, dict):
        return
    present = set(_argument_paths(arguments))
    for parameter in manifest.parameters:
        leaves = (
            parameter_semantic_leaves(parameter, arguments[parameter.name], partial=True)
            if parameter.name in arguments
            else parameter_semantic_leaves(parameter, partial=True)
        )
        for leaf in leaves:
            if leaf.path not in present:
                yield parameter.name, leaf.parameter


def generate_linking_hints_for_plan(
    plan_steps: list[dict[str, object]],
    max_suggestions_per_param: int = 3,
) -> dict[str, list[str]]:
    """Suggest sources for missing leaves while retaining every supplied plan argument.

    Args:
        plan_steps: Ordered steps with step_id, tool_name and optional parameters.
        max_suggestions_per_param: Maximum references per outer argument, shared by its leaves.

    Returns:
        Step-qualified consumer paths mapped to ordered, shape-compatible sources.
    """
    hints: dict[str, list[str]] = {}
    if max_suggestions_per_param <= 0:
        return hints
    try:
        manifests = {manifest.name: manifest for manifest in available_manifests()}
        step_tool_mapping: dict[str, str] = {}
        preceding: list[str] = []
        for step in plan_steps:
            step_id, tool_name = step.get("step_id"), step.get("tool_name")
            if not isinstance(step_id, str) or not isinstance(tool_name, str):
                continue
            manifest = manifests.get(tool_name)
            if manifest is not None:
                remaining: dict[str, int] = {}
                for argument, parameter in _missing_parameter_leaves(
                    manifest, step.get("parameters", {})
                ):
                    suggestions = _parameter_suggestions(
                        parameter,
                        preceding,
                        manifests,
                        step_tool_mapping,
                        remaining.setdefault(argument, max_suggestions_per_param),
                    )
                    if suggestions:
                        hints[f"{step_id}.{parameter.name}"] = suggestions
                        remaining[argument] -= len(suggestions)
            step_tool_mapping[step_id] = tool_name
            preceding.append(step_id)
        return hints
    except Exception as exc:
        logger.warning("linking_hints_failed", error_type=type(exc).__name__)
        return {}

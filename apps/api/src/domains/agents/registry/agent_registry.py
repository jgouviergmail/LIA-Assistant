"""
Agent Registry - the catalogue of what an agent turn may use.

One registry per application (a singleton set at boot), holding:
- the agent and tool manifests the planner and the ReAct loop read (the catalogue);
- the tool instances the executor invokes;
- the domain index built from those manifests;
- the checkpointer and the store the graph is compiled with.

A domain is its manifests (ADR-371): no compiled per-domain agent is registered
here. The half of this class that built and cached such agents left with the
generic agent builder (ADR-107 amendment 2026-12-22 (b)): nothing registered more
than one, and nothing ever asked for it.

Usage:
    # Once at app startup
    registry = AgentRegistry(checkpointer=postgres_checkpointer, store=context_store)
    initialize_catalogue(registry)
    set_global_registry(registry)

    # Anywhere
    manifest = get_global_registry().get_tool_manifest("search_contacts_tool")
"""

import threading
from typing import Any

from src.core.config import get_settings
from src.infrastructure.observability.logging import get_logger

from .catalogue import (
    AgentManifest,
    AgentManifestAlreadyRegistered,
    ToolManifest,
    ToolManifestAlreadyRegistered,
    ToolManifestNotFound,
)
from .domain_exemptions import is_platform_domain
from .domain_taxonomy import DOMAIN_REGISTRY, home_domain, is_mcp_domain

logger = get_logger(__name__)


class AgentRegistry:
    """
    The catalogue of an agent turn, with the two dependencies the graph is compiled with.

    It holds the agent and tool manifests, the tool instances and the domain
    index built from them; the checkpointer and the store are kept beside them
    for whoever compiles the graph or reaches the context store.

    Attributes:
        _checkpointer: The checkpointer the graph is compiled with (PostgreSQL).
        _store: The store context tools reach (PostgreSQL in production).

    Example:
        >>> registry = AgentRegistry(checkpointer=postgres_checkpointer, store=context_store)
        >>> initialize_catalogue(registry)
        >>> registry.get_tool_manifest("search_contacts_tool")
    """

    def __init__(self, checkpointer: Any | None = None, store: Any | None = None) -> None:
        """
        Initialize the registry with the graph's shared dependencies.

        Args:
            checkpointer: Checkpointer for state persistence. If None, a graph
                compiled from this registry does not persist state between runs
                (conversations and pending HITL questions are lost).
            store: Store for context management. If None, context tools have no
                shared state to reach.
        """
        self._checkpointer = checkpointer
        self._store = store

        # Catalogue manifests (Phase 1 - Planner)
        self._tool_manifests: dict[str, ToolManifest] = {}
        self._agent_manifests: dict[str, AgentManifest] = {}
        self._catalogue_lock = threading.RLock()

        # Domain index (Phase 3 - Multi-Domain Architecture): domain -> agents and tools
        self._domain_to_agents: dict[str, list[str]] = {}
        self._domain_to_tools: dict[str, list[str]] = {}

        # Tool instances for semantic architecture (LLM-Native Phase 5)
        # Maps tool names to actual LangChain StructuredTool instances
        # Used by tool_executor_node to invoke tools directly
        self._tool_instances: dict[str, Any] = {}
        self._tool_instances_lock = threading.RLock()

        logger.info(
            "agent_registry_initialized",
            has_checkpointer=checkpointer is not None,
            has_store=store is not None,
        )

    # ========================================================================
    # Catalogue Manifest Management (Phase 1 - Planner)
    # ========================================================================

    def register_agent_manifest(self, manifest: AgentManifest, override: bool = False) -> None:
        """
        Register an agent manifest in the catalogue.

        Args:
            manifest: AgentManifest describing the agent
            override: If True, allows overriding existing manifest

        Raises:
            AgentManifestAlreadyRegistered: If manifest already exists and override=False

        Example:
            >>> manifest = AgentManifest(
            ...     name="contact_agent",
            ...     description="Agent for Google Contacts",
            ...     tools=["search_contacts_tool"],
            ...     version="1.0.0"
            ... )
            >>> registry.register_agent_manifest(manifest)
        """
        with self._catalogue_lock:
            if manifest.name in self._agent_manifests and not override:
                raise AgentManifestAlreadyRegistered(manifest.name)

            self._agent_manifests[manifest.name] = manifest

            logger.info(
                "catalogue_agent_registered",
                agent=manifest.name,
                version=manifest.version,
                tool_count=len(manifest.tools),
                override=override,
            )

    def register_tool_manifest(self, manifest: ToolManifest, override: bool = False) -> None:
        """
        Register a tool manifest in the catalogue.

        Args:
            manifest: ToolManifest describing the tool
            override: If True, allows overriding existing manifest

        Raises:
            ToolManifestAlreadyRegistered: If manifest already exists and override=False
            ValueError: If serves_domains names a domain absent from DOMAIN_REGISTRY

        Example:
            >>> manifest = ToolManifest(
            ...     name="search_contacts_tool",
            ...     agent="contact_agent",
            ...     description="Search Google Contacts",
            ...     parameters=[...],
            ...     cost=CostProfile(...),
            ...     permissions=PermissionProfile(...),
            ...     version="1.0.0"
            ... )
            >>> registry.register_tool_manifest(manifest)
        """
        unknown_domains = [d for d in manifest.serves_domains if d not in DOMAIN_REGISTRY]
        if unknown_domains:
            raise ValueError(
                f"Tool '{manifest.name}' declares serves_domains={unknown_domains} "
                f"which are absent from DOMAIN_REGISTRY. A domain nobody knows makes "
                f"the tool silently unreachable instead of cross-domain."
            )

        with self._catalogue_lock:
            if manifest.name in self._tool_manifests and not override:
                raise ToolManifestAlreadyRegistered(manifest.name)

            # Log warning if agent manifest not registered yet
            if manifest.agent not in self._agent_manifests:
                logger.warning(
                    "catalogue_tool_orphan",
                    tool=manifest.name,
                    agent=manifest.agent,
                    message=f"Tool '{manifest.name}' registered before agent '{manifest.agent}'",
                )

            self._tool_manifests[manifest.name] = manifest

            logger.info(
                "catalogue_tool_registered",
                tool=manifest.name,
                agent=manifest.agent,
                version=manifest.version,
                override=override,
            )

    def get_tool_manifest(self, name: str) -> ToolManifest:
        """
        Retrieve a tool manifest by name.

        Args:
            name: Tool name

        Returns:
            ToolManifest

        Raises:
            ToolManifestNotFound: If manifest not found

        Example:
            >>> manifest = registry.get_tool_manifest("search_contacts_tool")
            >>> print(manifest.cost.est_tokens_in)
        """
        with self._catalogue_lock:
            if name not in self._tool_manifests:
                raise ToolManifestNotFound(name)
            return self._tool_manifests[name]

    # ========================================================================
    # Tool Instance Management (LLM-Native Semantic Architecture - Phase 5)
    # ========================================================================

    def register_tool_instance(self, name: str, tool_instance: Any, override: bool = False) -> None:
        """
        Register a tool instance (LangChain StructuredTool) for direct invocation.

        This is used by the semantic architecture's tool_executor_node to invoke
        tools directly without going through agent subgraphs.

        Args:
            name: Tool name (must match the manifest name)
            tool_instance: LangChain BaseTool/StructuredTool instance
            override: If True, allows overriding existing instance

        Raises:
            ValueError: If name is empty or tool_instance is None

        Example:
            >>> from src.domains.agents.tools.emails_tools import get_emails_tool
            >>> registry.register_tool_instance("get_emails_tool", get_emails_tool)
        """
        if not name:
            raise ValueError("Tool name cannot be empty")
        if tool_instance is None:
            raise ValueError(f"Tool instance for '{name}' cannot be None")

        with self._tool_instances_lock:
            if name in self._tool_instances and not override:
                logger.warning(
                    "tool_instance_already_registered",
                    tool_name=name,
                    message="Use override=True to replace",
                )
                return

            self._tool_instances[name] = tool_instance
            logger.info(
                "tool_instance_registered",
                tool_name=name,
                tool_type=type(tool_instance).__name__,
                override=override,
            )

    def get_tool_instance(self, name: str) -> Any | None:
        """
        Retrieve a tool instance by name.

        Used by tool_executor_node in the semantic architecture to invoke
        tools directly.

        Args:
            name: Tool name

        Returns:
            LangChain BaseTool/StructuredTool instance, or None if not found

        Example:
            >>> tool = registry.get_tool_instance("get_emails_tool")
            >>> if tool:
            ...     result = await tool.ainvoke({"query": "test"}, config=config)
        """
        with self._tool_instances_lock:
            return self._tool_instances.get(name)

    def list_tool_instances(self) -> list[str]:
        """
        List all registered tool instance names.

        Returns:
            List of tool names with registered instances
        """
        with self._tool_instances_lock:
            return list(self._tool_instances.keys())

    def list_agent_manifests(self) -> list[AgentManifest]:
        """
        List all registered agent manifests.

        Returns:
            List of AgentManifest

        Example:
            >>> manifests = registry.list_agent_manifests()
            >>> for m in manifests:
            ...     print(f"{m.name} v{m.version}")
        """
        with self._catalogue_lock:
            return list(self._agent_manifests.values())

    def list_tool_manifests(self, agent: str | None = None) -> list[ToolManifest]:
        """
        List tool manifests (optionally filtered by agent).

        Args:
            agent: If provided, only return tools for this agent

        Returns:
            List of ToolManifest

        Example:
            >>> # All tools
            >>> all_tools = registry.list_tool_manifests()
            >>> # Tools for contacts agent only
            >>> contacts_tools = registry.list_tool_manifests(agent="contact_agent")
        """
        with self._catalogue_lock:
            manifests = list(self._tool_manifests.values())
            if agent:
                manifests = [m for m in manifests if m.agent == agent]
            return manifests

    def _build_domain_index(self) -> None:
        """
        Build reverse index: domain -> agents -> tools.

        Called after catalogue initialization, and again once MCP agents are
        registered. Since the filtered catalogue export left (2026-12-04, it had
        no caller: the planner's catalogue is built by ``SmartCatalogueService``
        from the turn catalogue), nothing reads the two mappings any more: what
        this pass still does for an operator is the warning below, about an
        agent whose domain the taxonomy does not know.

        Architecture:
            - Asks ``home_domain`` where an agent lives (contact_agent -> contact)
            - Cross-references with DOMAIN_REGISTRY for validation
            - Builds bidirectional mappings for O(1) lookups

        Example Index:
            _domain_to_agents = {
                "contacts": ["contact_agent"],
                "email": ["email_agent"],
            }
            _domain_to_tools = {
                "contacts": ["search_contacts_tool", "list_contacts_tool"],
                "email": ["send_email_tool", "get_emails_tool"],
            }

        Design Notes:
            - Validates against DOMAIN_REGISTRY (warns if mismatch)
            - Thread-safe via catalogue_lock

        Performance:
            - O(n) build time where n = number of agents + tools
            - O(1) lookup time via dict index
            - Called once at startup or when catalogue changes
        """
        with self._catalogue_lock:
            # Clear existing index
            self._domain_to_agents.clear()
            self._domain_to_tools.clear()

            # Build agent index
            for agent_name, agent_manifest in self._agent_manifests.items():
                domain = home_domain(agent_name)

                # Validate against DOMAIN_REGISTRY (skip warning for dynamic MCP domains)
                if (
                    domain not in DOMAIN_REGISTRY
                    and not is_mcp_domain(domain)
                    and not is_platform_domain(domain)
                ):
                    logger.warning(
                        "domain_index_agent_unknown_domain",
                        agent=agent_name,
                        extracted_domain=domain,
                        message=f"Agent domain '{domain}' not in DOMAIN_REGISTRY. "
                        f"Add to domain_taxonomy.py for proper filtering.",
                    )
                    # Still index it (defensive programming)

                # Add agent to domain mapping
                if domain not in self._domain_to_agents:
                    self._domain_to_agents[domain] = []
                self._domain_to_agents[domain].append(agent_name)

                # Build tool index for this agent
                if domain not in self._domain_to_tools:
                    self._domain_to_tools[domain] = []

                for tool_name in agent_manifest.tools:
                    if tool_name in self._tool_manifests:
                        self._domain_to_tools[domain].append(tool_name)

            logger.info(
                "domain_index_built",
                domains=list(self._domain_to_agents.keys()),
                agents_count=sum(len(agents) for agents in self._domain_to_agents.values()),
                tools_count=sum(len(tools) for tools in self._domain_to_tools.values()),
            )

    def rebuild_domain_index(self) -> None:
        """
        Rebuild the domain → agents/tools index.

        Public wrapper for _build_domain_index(). Call after registering
        new agents or tools dynamically (e.g., MCP tools at startup).
        """
        self._build_domain_index()

    # ========================================================================
    # Semantic Tool Selector (Router Enhancement)
    # ========================================================================

    async def initialize_semantic_tool_selector(self) -> None:
        """
        Initialize the SemanticToolSelector with tool manifests.

        Nothing initializes the selector lazily: a turn reads ``is_initialized()``
        and runs unranked while it is False. The boot calls this once; when that
        attempt fails, the background recovery calls it again until the selector
        is ready (``tool_selector_recovery``, ADR-163 amendment 2026-11-26).

        Prerequisites:
            - Tool manifests must be registered before calling this method
            - The memory embeddings provider must be reachable (a cache hit needs no call)

        Performance:
            - Embedding the whole catalogue: tens of seconds on a cache miss
              (48 s for 1,816 texts on 2026-11-25), nothing on a hit
            - Results are cached in the tool selector singleton and on disk (ADR-163)

        Raises:
            Exception: Whatever the initialization raised, re-raised after logging.
        """
        settings = get_settings()

        from src.domains.agents.services import SemanticToolSelector

        # Get tool manifests for initialization
        with self._catalogue_lock:
            tool_manifests = list(self._tool_manifests.values())

        if not tool_manifests:
            logger.warning(
                "semantic_tool_selector_skip",
                reason="No tool manifests registered",
            )
            return

        logger.info(
            "semantic_tool_selector_initializing",
            tool_count=len(tool_manifests),
            softmax_temperature=settings.v3_tool_softmax_temperature,
            calibrated_primary_min=settings.v3_tool_calibrated_primary_min,
            max_tools=settings.semantic_tool_selector_max_tools,
        )

        try:
            # Get the singleton instance and initialize it with settings
            selector = await SemanticToolSelector.get_instance()
            await selector.initialize(
                tool_manifests=tool_manifests,
                max_tools=settings.semantic_tool_selector_max_tools,
                softmax_temperature=settings.v3_tool_softmax_temperature,
                calibrated_primary_min=settings.v3_tool_calibrated_primary_min,
            )

            logger.info(
                "semantic_tool_selector_initialized",
                tool_count=len(tool_manifests),
            )

        except Exception as e:
            logger.error(
                "semantic_tool_selector_initialization_failed",
                error=str(e),
                error_type=type(e).__name__,
            )
            raise

    # ========================================================================
    # HITL (Human-in-the-Loop) Helper Methods
    # ========================================================================

    def requires_tool_approval(self, tool_name: str) -> bool:
        """
        Check if a specific tool requires HITL approval.

        Queries the tool's manifest for permissions.hitl_required field.
        This is the single source of truth for HITL approval requirements.

        Args:
            tool_name: Name of the tool to check.

        Returns:
            True if tool requires approval, False otherwise.
            Returns False if tool not found (defensive behavior).

        Example:
            >>> registry.requires_tool_approval('search_contacts_tool')
            True
            >>> registry.requires_tool_approval('get_context_state')
            False
            >>> registry.requires_tool_approval('unknown_tool')
            False  # Defensive: missing manifest = no approval

        Note:
            This method is thread-safe and uses the catalogue lock.
            Defensive programming: Returns False if manifest not found
            to prevent crashes in runtime approval checks.

        Migration Note:
            - Legacy: Pattern matching against settings.tool_approval_required
            - Current: Manifest-driven via permissions.hitl_required
            - Benefit: Single source of truth, no duplication, type-safe
        """
        with self._catalogue_lock:
            if tool_name not in self._tool_manifests:
                logger.warning(
                    "tool_manifest_not_found_hitl_check",
                    tool_name=tool_name,
                    message="Tool not in registry, defaulting to no approval required (defensive)",
                )
                return False

            manifest = self._tool_manifests[tool_name]
            requires_hitl = manifest.permissions.hitl_required

            logger.debug(
                "tool_approval_check",
                tool_name=tool_name,
                requires_approval=requires_hitl,
                source="manifest.permissions.hitl_required",
            )

            return requires_hitl

    # ========================================================================
    # Semantic Type Analysis (Cross-Domain Intelligence)
    # ========================================================================

    def get_required_semantic_types_for_domains(
        self, domains: list[str]
    ) -> dict[str, list[tuple[str, str]]]:
        """
        Get semantic types required by tools in the specified domains.

        Used by QueryAnalyzerService to determine if domain expansion is needed
        based on what semantic types the selected tools require.

        Args:
            domains: List of domain names to analyze (e.g., ["routes"])

        Returns:
            Dict mapping semantic_type to list of (tool_name, param_name) tuples.
            Example: {"physical_address": [("get_route_tool", "destination")]}

        Example:
            >>> required = registry.get_required_semantic_types_for_domains(["routes"])
            >>> # Returns: {"physical_address": [("get_route_tool", "destination"), ("get_route_tool", "origin")]}

        Architecture Note:
            Combined with get_semantic_type_providers(), enables:
            1. Check what semantic types routes tools need (physical_address)
            2. Check if query provides this (person name != physical_address)
            3. Find which domain provides it (contacts)
            4. Auto-expand domains to include provider
        """
        required_types: dict[str, list[tuple[str, str]]] = {}

        with self._catalogue_lock:
            for tool_name, manifest in self._tool_manifests.items():
                # Check if tool belongs to one of the requested domains
                if home_domain(manifest.agent) not in domains:
                    continue

                # Check parameters for semantic_type requirements
                for param in manifest.parameters:
                    if hasattr(param, "semantic_type") and param.semantic_type:
                        sem_type = param.semantic_type
                        if sem_type not in required_types:
                            required_types[sem_type] = []
                        required_types[sem_type].append((tool_name, param.name))

        return required_types

    # ========================================================================
    # Existing Helper Methods
    # ========================================================================

    def get_checkpointer(self) -> Any | None:
        """
        Get the shared checkpointer.

        Returns:
            Checkpointer instance or None if not configured.

        Example:
            >>> checkpointer = registry.get_checkpointer()
            >>> if checkpointer:
            ...     # Checkpointer is available
        """
        return self._checkpointer

    def get_store(self) -> Any | None:
        """
        Get the shared store.

        Returns:
            Store instance or None if not configured.

        Example:
            >>> store = registry.get_store()
            >>> if store:
            ...     # Store is available
        """
        return self._store

    def get_stats(self) -> dict[str, Any]:
        """
        Get registry statistics.

        Returns:
            Dictionary with registry stats (dependencies held, catalogue).

        Example:
            >>> stats = registry.get_stats()
            >>> print(f"Catalogue: {stats['catalogue']['agent_manifests']} agents, {stats['catalogue']['tool_manifests']} tools")
        """
        with self._catalogue_lock:
            return {
                "has_checkpointer": self._checkpointer is not None,
                "has_store": self._store is not None,
                "catalogue": {
                    "agent_manifests": len(self._agent_manifests),
                    "tool_manifests": len(self._tool_manifests),
                    "agents": list(self._agent_manifests.keys()),
                    "tools": list(self._tool_manifests.keys()),
                },
            }


# ============================================================================
# Global Registry Singleton
# ============================================================================

_global_registry: AgentRegistry | None = None
_global_registry_lock = threading.Lock()


def get_global_registry() -> AgentRegistry:
    """
    Get the global agent registry singleton.

    This function ensures a single registry instance across the application.
    The registry is initialized lazily on first access.

    Returns:
        Global AgentRegistry instance.

    Example:
        >>> registry = get_global_registry()
        >>> manifest = registry.get_tool_manifest("search_contacts_tool")

    Note:
        The global registry is initialized without checkpointer/store.
        You should call set_global_registry() during app startup with
        the actual checkpointer and store instances.
    """
    global _global_registry

    if _global_registry is None:
        with _global_registry_lock:
            if _global_registry is None:
                logger.warning(
                    "global_registry_lazy_init",
                    message="Global registry not initialized, creating without deps. "
                    "Consider calling set_global_registry() at app startup.",
                )
                _global_registry = AgentRegistry()

    return _global_registry


def set_global_registry(registry: AgentRegistry) -> None:
    """
    Set the global agent registry singleton.

    Call this during application startup to configure the registry
    with checkpointer and store.

    Args:
        registry: Configured AgentRegistry instance.

    Example:
        >>> # In main.py or startup event
        >>> registry = AgentRegistry(
        ...     checkpointer=postgres_checkpointer,
        ...     store=context_store
        ... )
        >>> initialize_catalogue(registry)
        >>> set_global_registry(registry)

    Note:
        This should be called once during app startup, before any
        catalogue access via get_global_registry().
    """
    global _global_registry

    with _global_registry_lock:
        _global_registry = registry
        logger.info("global_registry_set", stats=registry.get_stats())


def reset_global_registry() -> None:
    """
    Reset the global registry singleton (for testing).

    Example:
        >>> # In test teardown
        >>> reset_global_registry()
    """
    global _global_registry

    with _global_registry_lock:
        _global_registry = None
        logger.debug("global_registry_reset")


__all__ = [
    "AgentRegistry",
    "get_global_registry",
    "reset_global_registry",
    "set_global_registry",
]

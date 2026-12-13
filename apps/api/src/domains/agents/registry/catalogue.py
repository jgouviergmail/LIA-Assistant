"""
Declarative catalogue for agents and tools.

This module defines manifests that exhaustively describe agents and tools
available in the system. These manifests serve as a single source of truth for:
- The LLM planner (plan generation)
- The validator (permission, cost, and parameter validation)
- The orchestrator (plan execution)
- Documentation (automatic inventory)

Architecture:
- AgentManifest: Agent description (name, tools, version)
- ToolManifest: Complete tool description (params, outputs, cost, permissions)
- CostProfile: Cost and latency estimation
- PermissionProfile: Scopes, roles, data classification, HITL
- ParameterSchema: Pydantic validation for input parameters
- OutputFieldSchema: Output field documentation

Usage:
    from .catalogue import ToolManifest, AgentManifest, CostProfile

    manifest = ToolManifest(
        name="get_contacts_tool",
        agent="contact_agent",
        description="Search Google contacts",
        parameters=[...],
        cost=CostProfile(est_tokens_in=150, est_tokens_out=400),
        permissions=PermissionProfile(required_scopes=["google_contacts.read"]),
        version="1.0.0",
    )
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final, Literal, get_args

from src.core.constants import (
    DEFAULT_TOOL_TIMEOUT_MS,
    EXECUTION_ENGINES,
    EXECUTION_MODE_PIPELINE,
    MCP_TOOL_NAME_PREFIX,
)
from src.core.field_names import FIELD_RESULT
from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.registry.value_contracts import (
    SemanticDisposition,
    SemanticFieldRole,
)

# =============================================================================
# Tool Category for Strategy-Based Filtering
# =============================================================================

ToolCategory = Literal[
    "search",  # Search/get tools - unified category (get_emails, get_contacts, etc.)
    "create",  # Create/add tools (create_event, create_task)
    "update",  # Update/modify tools (update_event, update_contact)
    "delete",  # Delete/remove tools (delete_event, delete_task)
    "send",  # Send/communicate tools (send_email, send_notification)
    "readonly",  # Read-only external tools (get_weather, search_wikipedia)
    "system",  # System/context tools (resolve_reference, get_context_list)
    # NOTE: "list" and "details" categories removed (2026-01 simplification)
    # - All get/search/list operations are now unified under "search"
    # - Use get_*_tool pattern for unified data retrieval
]

# =============================================================================
# Mutation Policy — what confirmation a non-read-only tool owes (ADR-263)
# =============================================================================
#
# The category says WHAT a tool does; the policy says WHAT THE USER IS ASKED
# before it does it. Measured 2026-09-03: 13 native tools classified as
# mutations had no confirmation gate in either execution mode, and nothing said
# whether that was a decision or an omission.
#
# Owner rule (2026-09-03): a confirmation is owed by a mutation that MODIFIES,
# DELETES or COMMUNICATES TO A THIRD PARTY; never by a read; and never out of
# paranoia — a card the user did not need is a card they stop reading.
#
# ``permissions.hitl_required`` answers a DIFFERENT question: does ReAct pause
# before this call? A tool may be paused on for its COST rather than its effect
# — ``delegate_to_sub_agent_tool`` opens a whole read-only research loop, asks
# the user because that is expensive, and changes nothing in the world. Deriving
# the policy from the flag would have classified it as a mutation and, once the
# gate refused unconfirmed ones, made it unusable in pipeline mode. The two
# questions stay separate.

MutationPolicy = Literal[
    "read",  # acts on nothing: the explicit "no confirmation is owed"
    "draft",  # the tool returns a draft; the draft IS the confirmation
    "confirm",  # pre-execution confirmation card, in BOTH execution modes
    "direct",  # explicitly permitted communication; requires a scoped durable claim
    "reversible",  # executes and is journaled; one call undoes it
    "artefact",  # produces a local artefact for the user, no third-party effect
    "sandboxed",  # runs inside the throwaway container (SEC-001)
]

MUTATION_POLICIES: frozenset[str] = frozenset(
    {"read", "draft", "confirm", "direct", "reversible", "artefact", "sandboxed"}
)

#: The policies of a tool that ACTS. ``read`` is the only value that claims the
#: tool changes nothing.
ACTING_POLICIES: frozenset[str] = MUTATION_POLICIES - {"read"}

#: Policies that EXEMPT an acting tool from a confirmation. ``draft`` and
#: ``confirm`` ask the user, so they justify themselves; the other three must
#: say in writing why the user is not asked. Direct communication is an explicit
#: product exception, never an inference from MCP annotations or reversibility.
POLICIES_REQUIRING_REASON: frozenset[str] = frozenset(
    {"direct", "reversible", "artefact", "sandboxed"}
)

#: The ONLY category exempt from declaring a policy — and the exemption is
#: measured, not comfortable. Native tools now declare their category; historically,
#: ``search`` came from ``get_*``/``search_*``/``list_*`` names, while ``readonly``
#: was the inference fallback. That fallback is where the dangerous tools landed:
#: ``claude_server_act_tool`` (changes the production server), ``run_python_tool`` (runs model-authored code) and
#: ``delegate_to_sub_agent_tool`` (a whole ReAct loop) are all declared
#: read-only — deliberately, to keep the semantic validator from rerouting them
#: (ADR-256 §C) — so exempting "read-only" would have exempted exactly them.
#: ``readonly`` and ``system`` tools therefore declare ``read`` explicitly: one
#: cheap true statement instead of an inherited silence.
POLICY_EXEMPT_CATEGORIES: frozenset[str] = frozenset({"search"})

#: Categories whose very name says the tool acts — declaring ``read`` there is
#: a contradiction, not a decision.
MUTATING_CATEGORIES: frozenset[str] = frozenset({"create", "update", "delete", "send"})

#: A read of the person's data, from LIA (``search``) or from the outside world
#: (``readonly``). Both are data reads. ``system`` is not one: it names LIA's
#: own context tools.
DATA_READ_CATEGORIES: frozenset[str] = frozenset({"search", "readonly"})

# Why a tool may act without one of MUTATING_CATEGORIES: doctrine, shared like the
# reasons below rather than retyped per tool.
_REASON_OWN_CONTEXT: Final[str] = (
    "Changes only LIA's own conversation context: no data of the person."
)
_REASON_VALIDATOR_LEAVES_IT: Final[str] = (
    "Kept out of the semantic validator's mutation net on purpose (ADR-256 §C)."
)
_REASON_BROWSER_DOWNLOAD: Final[str] = "Starts a download in the person's browser: no data changes."
_REASON_EXPORT_FILE: Final[str] = "Builds a file of the person's own records: no data changes."
_REASON_CONNECTION_TEST: Final[str] = "Tests one connection: no data changes."

#: The native tools that ACT under a category that is not one of MUTATING_CATEGORIES, each
#: with why. Every other acting native tool declares the category of its act: a writer filed
#: ``system`` reads as a read to the validator's mutation net, to the bulk-approval threshold
#: and to the outcome evidence (ADR-256 §C; 47 application commands were, until 2026-11-30).
ACTING_WITHOUT_MUTATING_CATEGORY: Final[Mapping[str, str]] = {
    "set_current_item": _REASON_OWN_CONTEXT,
    "activate_skill_tool": _REASON_OWN_CONTEXT,
    "claude_server_act_tool": _REASON_VALIDATOR_LEAVES_IT,
    "run_python_tool": _REASON_VALIDATOR_LEAVES_IT,
    "download_lia_account_export_tool": _REASON_BROWSER_DOWNLOAD,
    "download_lia_generated_asset_tool": _REASON_BROWSER_DOWNLOAD,
    "download_lia_knowledge_archive_tool": _REASON_BROWSER_DOWNLOAD,
    "download_lia_knowledge_document_tool": _REASON_BROWSER_DOWNLOAD,
    "download_lia_meeting_pdf_tool": _REASON_BROWSER_DOWNLOAD,
    "download_lia_saved_answer_tool": _REASON_BROWSER_DOWNLOAD,
    "download_lia_skill_tool": _REASON_BROWSER_DOWNLOAD,
    "export_lia_interests_tool": _REASON_EXPORT_FILE,
    "export_lia_journals_tool": _REASON_EXPORT_FILE,
    "export_lia_memories_tool": _REASON_EXPORT_FILE,
    "test_lia_personal_mcp_connection_tool": _REASON_CONNECTION_TEST,
}

#: The native tools whose effect is decided INSIDE the call, act by act, each with why. Such
#: a tool is a delegated loop: it reads or acts as its task goes, and asks the person itself
#: before every act that commits them. Its category keeps naming the guarded side (ADR-256
#: §C) for whatever reads a category — the admission net, the bulk threshold. Its EFFECT, at
#: plan time, is unknown (:func:`tool_effect`): neither a write an intent check may claim, nor
#: a read a read-only surface may offer. Filed as a write, every READ request planned on the
#: browsing task was refused before a page was opened; filed as an action, what it read
#: proved no read goal and bought the ReAct loop a recovery pass (measured 2026-12-10,
#: ADR-059 amendment (k)).
EFFECT_DECIDED_INSIDE: Final[Mapping[str, str]] = {
    "browser_task_tool": (
        "Browses as its task goes: it holds every act that carries something of the person "
        "and asks them inside the task, or refuses it when nobody can be asked."
    ),
}

# Shared justifications for the policies that skip a confirmation. Factored
# here because they are DOCTRINE, not per-tool data: the same sentence covers
# three lights and two label tools, and a doctrine that is retyped drifts.
REASON_UNDONE_BY_ONE_CALL: Final[str] = (
    "Undone by one more call of the same tool; the owner refused a card per action."
)
REASON_REOPENED_BY_AN_UPDATE: Final[str] = (
    "Reopened by an ordinary update; nothing leaves the account."
)
REASON_ADDITIVE_METADATA: Final[str] = (
    "Additive metadata on the user's own items; the opposite call restores them."
)
REASON_LOCAL_ARTEFACT: Final[str] = (
    "Produces a local artefact for the user; no effect at a third party."
)
REASON_SANDBOXED_CONTAINER: Final[str] = (
    "Runs in the throwaway container (SEC-001): no host filesystem, and no network "
    "beyond the hosts a run declares and the person or the operator permits (ADR-298)."
)
REASON_USER_VISIBLE_CONTROL: Final[str] = (
    "Navigation under the user's visible control; an act that carries something of the "
    "person is held and asked inside the task, as its own draft (ADR-059)."
)
REASON_INTERNAL_CONTEXT: Final[str] = (
    "Changes only LIA's own conversation context: no user data, no third party."
)

#: How a read tool's data reaches the response model in PIPELINE mode (ADR-347).
#: The ReAct loop hands every tool result's data block to the model whatever
#: this says (ADR-286); the pipeline response read a step's message and its
#: registry items alone until ADR-347 gave it the same block.
PipelineDataChannel = Literal[
    # The default: what ``structured_data`` carries beyond the registry items
    # is projected into the step's data block.
    "data_block",
    # The message IS the data, rendered for the model: the block would repeat
    # it, or contradict it.
    "message",
    # A sub-agent's analysis, wrapped in ``<SubAgentAnalysis>`` by the response
    # formatter itself.
    "sub_agent_analysis",
]

#: The same vocabulary as a set, derived so the two can never disagree.
PIPELINE_DATA_CHANNELS: frozenset[str] = frozenset(get_args(PipelineDataChannel))

#: The channel a read tool has unless it declares another, with a reason.
DEFAULT_PIPELINE_DATA_CHANNEL: Final[PipelineDataChannel] = "data_block"

# System tools that should ALWAYS be included regardless of strategy
SYSTEM_TOOL_NAMES = frozenset(
    {
        "resolve_reference",
        "get_context_list",
        "get_context_state",
        "list_active_domains",
        "set_current_item",
        "local_query_engine_tool",
    }
)

# ============================================================================
# Cost & Performance
# ============================================================================


@dataclass(frozen=True)
class CostProfile:
    """
    Cost and performance profile for a tool.

    Used for:
    - Total plan cost estimation (validation before execution)
    - Observability metrics (estimated vs actual comparison)
    - Optimization (identifying expensive tools)

    Attributes:
        est_tokens_in: Estimated number of input tokens (prompt + params)
        est_tokens_out: Estimated number of output tokens (response)
        est_cost_usd: Estimated cost in USD (based on model pricing)
        est_latency_ms: Estimated latency in milliseconds
    """

    est_tokens_in: int = 0
    est_tokens_out: int = 0
    est_cost_usd: float = 0.0
    est_latency_ms: int = 0

    def __post_init__(self) -> None:
        """Validate profile values."""
        if self.est_tokens_in < 0:
            raise ValueError("est_tokens_in must be >= 0")
        if self.est_tokens_out < 0:
            raise ValueError("est_tokens_out must be >= 0")
        if self.est_cost_usd < 0:
            raise ValueError("est_cost_usd must be >= 0")
        if self.est_latency_ms < 0:
            raise ValueError("est_latency_ms must be >= 0")


# ============================================================================
# Security & Permissions
# ============================================================================


@dataclass(frozen=True)
class PermissionProfile:
    """
    Permission and security profile for a tool.

    Defines security requirements:
    - Required OAuth scopes (e.g., google_contacts.read)
    - Authorized user roles (if restricted)
    - Data classification (PUBLIC, CONFIDENTIAL, SENSITIVE)
    - HITL (Human-In-The-Loop) approval requirement

    Attributes:
        required_scopes: List of required OAuth scopes
        allowed_roles: Authorized roles (empty = all roles allowed)
        data_classification: Data sensitivity level
        hitl_required: If True, requires user approval before execution
    """

    required_scopes: list[str] = field(default_factory=list)
    allowed_roles: list[str] = field(default_factory=list)
    data_classification: Literal[
        "PUBLIC", "INTERNAL", "CONFIDENTIAL", "SENSITIVE", "RESTRICTED"
    ] = "CONFIDENTIAL"
    hitl_required: bool = False


# ============================================================================
# Parameters & Validation
# ============================================================================


@dataclass(frozen=True)
class ParameterConstraint:
    r"""
    Validation constraint for a parameter.

    Supports standard Pydantic constraints:
    - min_length / max_length (strings)
    - minimum / maximum (numbers)
    - pattern (regex)
    - enum (allowed values)

    Attributes:
        kind: Constraint type
        value: Constraint value (type depends on kind)

    Examples:
        >>> ParameterConstraint(kind="min_length", value=1)
        >>> ParameterConstraint(kind="maximum", value=100)
        >>> ParameterConstraint(kind="pattern", value=r"^people/c\d+$")
        >>> ParameterConstraint(kind="enum", value=["ASC", "DESC"])
    """

    kind: Literal["min_length", "max_length", "minimum", "maximum", "pattern", "enum"]
    value: Any


@dataclass(frozen=True)
class ParameterSchema:
    """
    Validation schema for a tool parameter.

    Fully describes an input parameter:
    - Type (string, integer, number, boolean, array, object)
    - Required or optional
    - Description for documentation
    - Validation constraints
    - Full JSON schema (optional, for complex types)
    - Semantic type (for cross-domain LLM reasoning)

    Attributes:
        name: Parameter name (e.g., "query", "max_results")
        type: Pydantic type (string, integer, boolean, array, object)
        required: If True, parameter is mandatory
        description: Description for LLM and documentation
        constraints: List of validation constraints
        schema: Full JSON Schema (for complex types)
        semantic_type: Semantic type for cross-domain LLM reasoning.
                      Enables the planner to automatically understand dependencies
                      between tools. E.g., routes.destination (semantic_type="physical_address")
                      cannot receive a person name - the planner must first
                      call contacts to obtain the physical address.
                      Common types: "physical_address", "person_name", "email_address",
                      "phone_number", "event_id", "datetime", "coordinate".
                      Must reference a type registered in the semantic TypeRegistry
                      (enforced by tests/unit/domains/agents/semantic/
                      test_semantic_registry_integrity.py).

    Examples:
        >>> ParameterSchema(
        ...     name="query",
        ...     type="string",
        ...     required=True,
        ...     description="Search text",
        ...     constraints=[ParameterConstraint(kind="min_length", value=1)]
        ... )
        >>> ParameterSchema(
        ...     name="destination",
        ...     type="string",
        ...     required=True,
        ...     description="Physical address or coordinates",
        ...     semantic_type="physical_address"  # NOT a person name!
        ... )
    """

    name: str
    type: str  # "string", "integer", "boolean", "array", "object", etc.
    required: bool
    description: str
    constraints: list[ParameterConstraint] = field(default_factory=list)
    schema: dict[str, Any] | None = None  # Full JSON Schema if needed
    semantic_type: str | None = None  # Semantic type for cross-domain LLM reasoning
    # Optional search-reset role, read by the plan validator to neutralize params
    # the planner over-constrains on a search. Declared per tool (opt-in) instead
    # of guessing from param names. Currently supported value:
    #   "range_end" — an end-of-window date bound (e.g. time_max) that is emptied
    #     for open/relative queries carrying no user temporal reference, so the
    #     tool's own default window applies instead of a hallucinated narrow one.
    # Typed as a Literal so a typo in a manifest annotation fails MyPy rather than
    # silently disabling the reset.
    search_role: Literal["range_end"] | None = None
    # What this parameter accepts from a chained source; the guard admits a chained
    # field only when the ontology relates it to an accepted type (ADR-335).
    semantic_role: SemanticFieldRole | None = None
    semantic_disposition: SemanticDisposition | None = None


# ============================================================================
# Outputs & Documentation
# ============================================================================


@dataclass(frozen=True)
class OutputFieldSchema:
    """
    Schema for a tool output field.

    Documents the structure of returned data.
    Uses JSONPath to describe nested fields.

    Attributes:
        path: JSONPath to the field (e.g., "contacts[].name.display")
        type: Field type (string, integer, boolean, array, object)
        description: Field description
        nullable: If True, field can be null
        semantic_type: Semantic type of the output field.
                      Enables the LLM planner to understand that this field can
                      be used as input for another tool that requires
                      this semantic type. E.g., contacts[].addresses[].formattedValue
                      (semantic_type="physical_address") can feed routes.destination.

    Examples:
        >>> OutputFieldSchema(
        ...     path="contacts[].resource_name",
        ...     type="string",
        ...     description="Google contact identifier"
        ... )
        >>> OutputFieldSchema(
        ...     path="contacts[].addresses[].formattedValue",
        ...     type="string",
        ...     description="Formatted postal address",
        ...     semantic_type="physical_address"  # Can feed routes.destination
        ... )
    """

    path: str
    type: str
    description: str
    nullable: bool = False
    semantic_type: str | None = None  # Semantic type for cross-domain LLM reasoning
    # No role here: a field's meaning is the ontology relation from its card's
    # entity to its type (ADR-335 amendment 2026-12-06, semantic/source_grounding.py).
    semantic_disposition: SemanticDisposition | None = None


# ============================================================================
# Voice Weight (for dynamic voice trigger threshold estimation)
# ============================================================================


@dataclass(frozen=True)
class VoiceWeight:
    """
    Weight for dynamic voice trigger threshold estimation.

    Used to estimate result context size per domain/operation.
    Formula: estimated_chars = base_chars * operation_multiplier + (result_count * per_result_chars)

    Attributes:
        base_chars: Base character estimate for this domain (e.g., weather=100, emails=350)
        search_multiplier: Multiplier for search operations (default: 1.0)
        detail_multiplier: Multiplier for detail operations (default: 2.0)
        per_result_chars: Additional characters per returned result

    Examples:
        >>> VoiceWeight(base_chars=150, per_result_chars=50)  # contacts
        >>> VoiceWeight(base_chars=100, detail_multiplier=1.5)  # weather (simple)
        >>> VoiceWeight(base_chars=400, per_result_chars=100)  # wikipedia (verbose)
    """

    base_chars: int = 200
    search_multiplier: float = 1.0
    detail_multiplier: float = 2.0
    per_result_chars: int = 30

    def __post_init__(self) -> None:
        """Validate voice weights."""
        if self.base_chars < 0:
            raise ValueError("base_chars must be >= 0")
        if self.search_multiplier <= 0:
            raise ValueError("search_multiplier must be > 0")
        if self.detail_multiplier <= 0:
            raise ValueError("detail_multiplier must be > 0")
        if self.per_result_chars < 0:
            raise ValueError("per_result_chars must be >= 0")

    def estimate_chars(
        self,
        operation_type: str = "search",
        result_count: int = 1,
    ) -> int:
        """
        Estimate the number of characters produced by this operation.

        Args:
            operation_type: Operation type ("search", "detail", "list", etc.)
            result_count: Number of returned results

        Returns:
            Estimate in characters
        """
        # Determine the multiplier based on operation type
        if "detail" in operation_type.lower() or "get" in operation_type.lower():
            multiplier = self.detail_multiplier
        else:
            multiplier = self.search_multiplier

        # Calculate the estimate
        base = int(self.base_chars * multiplier)
        results_contribution = result_count * self.per_result_chars

        return base + results_contribution


# ============================================================================
# Display Metadata (for UI rendering of execution steps)
# ============================================================================


@dataclass(frozen=True)
class DisplayMetadata:
    """
    Display metadata for UI rendering of execution steps.

    Used for progressive display of execution steps in the interface:
    - Visual emoji for quick recognition
    - i18n key for translation (namespace: execution.steps.*)
    - Visibility (hide certain technical steps if needed)
    - Category for visual grouping

    Attributes:
        emoji: Emoji visually representing the action (e.g., "🔍", "📝", "✉️")
        i18n_key: Key for translation in namespace execution.steps
                  (e.g., "search_contacts" → "execution.steps.search_contacts")
        visible: If False, the step is not displayed in the UI (default: True)
        category: Category for visual grouping
                  - "system": Internal system operations (router, planner)
                  - "agent": Specialized agent execution
                  - "tool": External tool calls (Google API, etc.)
                  - "context": Context operations (save, get, clear)

    Examples:
        >>> DisplayMetadata(
        ...     emoji="🔍",
        ...     i18n_key="search_contacts",
        ...     visible=True,
        ...     category="tool"
        ... )
        >>> DisplayMetadata(
        ...     emoji="🧭",
        ...     i18n_key="router_decision",
        ...     visible=True,
        ...     category="system"
        ... )
    """

    emoji: str
    i18n_key: str
    visible: bool = True
    category: Literal["system", "agent", "tool", "context"] = "tool"

    def __post_init__(self) -> None:
        """Validate display metadata."""
        if not self.emoji:
            raise ValueError("emoji cannot be empty")
        if not self.i18n_key:
            raise ValueError("i18n_key cannot be empty")
        # Validate emoji is a single emoji character (basic check)
        if len(self.emoji) > 4:  # Allow for multi-codepoint emojis
            raise ValueError(f"emoji should be a single emoji character: {self.emoji}")


@dataclass(frozen=True)
class UnattendedStandIn:
    """The DRAFT tool a confirmation-free tool can stand in for, and when.

    Declared by the stand-in itself (ADR-314, amended 2026-09-27). Where a turn
    runs unattended (a routine), the draft tool is refused — nobody can confirm
    its draft — and, inside a ReAct loop, its refusal names this tool and the
    case it covers, so the loop can switch within the turn instead of reporting
    an action it could have taken. ``effects.gate.assert_unattended_stand_ins``
    checks at boot that the declaration can actually help.

    Attributes:
        tool: The draft tool this one stands in for.
        when: The case it covers, in the technical English the model reads
            (« the recipient is the user themselves »).
    """

    tool: str
    when: str


# ============================================================================
# Tool Manifest
# ============================================================================


@dataclass
class ToolManifest:
    """
    Complete tool manifest.

    Single source of truth exhaustively describing a tool:
    - Identity (name, agent, version)
    - Documentation (description, examples)
    - Contract (parameters, outputs)
    - Cost (tokens, latency)
    - Security (permissions, HITL)
    - Behavior (iterations, dry-run, context)

    This manifest is used by:
    - Planner: plan generation (via ``SmartCatalogueService._manifest_to_dict``)
    - Validator: parameter, permission, and cost validation
    - Orchestrator: execution and context management
    - Documentation: automatic docs generation

    Attributes:
        name: Unique tool name (e.g., "get_contacts_tool")
        agent: Owning agent name
        description: Complete description for LLM
        parameters: Parameter list with validation
        outputs: Output field documentation
        cost: Cost and performance profile
        permissions: Permission and security profile
        max_iterations: Max iterations (for iterative tools)
        supports_dry_run: If True, tool supports simulation mode
        reference_fields: Fields usable as contextual references
        context_key: Key for auto-save in Store (if applicable)
        field_mappings: Optional mapping of user-friendly names to API names (e.g., {"name": "names", "emails": "emailAddresses"})
        serves_domains: Extra domains this tool is reachable from, beyond its
            owning agent's domain (cross-domain tools only)
        examples: Input/output examples for documentation and tests
        version: Semver version of the tool
        updated_at: Last modification date
        maintainer: Responsible team

    Examples:
        >>> ToolManifest(
        ...     name="get_contacts_tool",
        ...     agent="contact_agent",
        ...     description="Search Google contacts by name, email, or phone",
        ...     parameters=[
        ...         ParameterSchema(name="query", type="string", required=True, ...)
        ...     ],
        ...     cost=CostProfile(est_tokens_in=150, est_tokens_out=400, ...),
        ...     permissions=PermissionProfile(required_scopes=["google_contacts.read"]),
        ...     context_key="contacts",
        ...     version="1.0.0"
        ... )
    """

    # Identity
    name: str
    agent: str
    description: str

    # Contract
    parameters: list[ParameterSchema]
    outputs: list[OutputFieldSchema]

    # Cost & Performance
    cost: CostProfile

    # Security
    permissions: PermissionProfile

    # Behavior
    #: Execution modes this tool may run in (ADR-249). Both by default; a
    #: restriction is a CONTRACT the planner catalogue reads, not a convention.
    execution_modes: frozenset[str] = EXECUTION_ENGINES
    max_iterations: int = 1
    supports_dry_run: bool = False
    # Explicit execution contracts: absence never implies concurrency or reuse.
    concurrency_safe: bool = False
    result_reuse_ttl_seconds: int | None = None
    exclusive_scope: str | None = None
    reference_fields: list[str] = field(default_factory=list)
    context_key: str | None = None
    context_save_mode: ContextSaveMode | None = None  # Explicit LIST/DETAILS override for auto-save
    #: The ontology class the tool's whole result describes, when its root fields are
    #: that class's properties (a created task's id and due date): what gives those
    #: fields a meaning a role can accept (ADR-335 amendment 2026-12-06). Checked at boot.
    result_class: str | None = None
    field_mappings: dict[str, str] | None = (
        None  # Maps user-friendly names to API-specific field names
    )

    # Documentation
    examples: list[dict[str, Any]] = field(default_factory=list)
    examples_in_prompt: bool = (
        True  # If False, examples excluded from planner prompt (use description instead)
    )

    # Semantic Search Optimization (LLM-Native Architecture)
    # Natural language phrases that describe user intents for this tool.
    # Used by SemanticToolSelector for embedding-based matching.
    # Include variations in English for optimal embedding performance.
    # Example: ["get my emails", "fetch recent messages", "read inbox", "list received mails"]
    semantic_keywords: list[str] = field(default_factory=list)

    # Reference examples for Planner guidance (Phase 5.1 - Multi-Domain Architecture)
    # Documents valid $steps.STEP_ID.PATH patterns for this tool's output
    # This enables the Planner LLM to generate correct references without guessing
    # Example: ["contacts[0].resource_name", "contacts[*].emails", "total"]
    reference_examples: list[str] = field(default_factory=list)

    # Extra domains this tool is REACHABLE from, beyond its owning agent's own
    # domain (ADR-191). Catalogue filtering drops out-of-domain manifests BEFORE
    # consulting any semantic score, so a genuinely cross-domain tool is
    # invisible to every query the analyzer classifies elsewhere — however well
    # it scores. Measured 2026-08-01: get_person_overview_tool (domain
    # `contact`, score 0.853, the catalogue's best) was absent from the planner
    # catalogue for a `peer` query, where the analyzer prompt sends every
    # question about a connected user.
    # Declare ONLY domains the tool genuinely serves: each extra domain widens
    # the candidate set for every query in it. Validated at registration against
    # DOMAIN_REGISTRY — an unknown domain is a boot failure, never a silent
    # no-op.
    serves_domains: list[str] = field(default_factory=list)

    # Tools that are ONE affordance and only usable together (ADR-293
    # amendment, 2026-09-20): the ReAct selector binds a unit whole or not at
    # all, on its best member's rank and one coverage seat. Measured on dev: the
    # ranking placed `activate_skill_tool` and dropped `run_skill_script`, so
    # the loop activated the skill, could not run its script, and answered in
    # prose — a tool nobody can follow up is a dead end (ADR-249's rule).
    binding_unit: str | None = None

    # Versioning
    version: str = "1.0.0"
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    maintainer: str = "Team AI"

    # Display (optional - for UI rendering of execution steps)
    display: DisplayMetadata | None = None

    # Voice (optional - for dynamic voice trigger threshold estimation)
    # Provides domain-specific weights for estimating result context size
    voice_weight: VoiceWeight | None = None

    # Tool Category for Strategy-Based Filtering
    # Used to filter tools based on user intent (action, detail, search, list)
    # Mandatory for natives (boot-checked); only third parties may infer from their name.
    tool_category: ToolCategory | None = None

    # ADR-263: the confirmation this tool owes before it acts. None on a
    # read-only tool (a read owes nothing); mandatory on every other NATIVE
    # tool, enforced at boot by assert_mutation_policy_completeness(). A
    # third-party MCP tool never declares it: derive_mcp_mutation_policy sets
    # ``confirm`` whatever its server declares, a hint granting no permission.
    mutation_policy: MutationPolicy | None = None

    # Mandatory for the policies that exempt a mutation from a confirmation
    # (POLICIES_REQUIRING_REASON): one English sentence saying why the user is
    # not asked. An exemption nobody wrote down is an omission nobody can audit.
    mutation_policy_reason: str | None = None

    # ADR-314 (amended 2026-09-27): the draft tool this confirmation-free tool
    # stands in for where nobody can confirm, and in which case — named in that
    # draft's unattended refusal inside a ReAct loop. Measured 2026-09-27: told
    # only that the send waited for the user, a routine that had picked
    # send_email_tool sent nothing, while send_email_to_me_tool would have.
    stands_in_unattended_for: UnattendedStandIn | None = None

    # ADR-347: how this tool's data reaches the response model in pipeline
    # mode. A read tool's ``structured_data`` that no registry item carries is
    # projected into its step's data block; a tool whose message already
    # renders that data, or that returns a sub-agent's analysis the response
    # formatter wraps, declares so with one English sentence saying why —
    # checked at boot by assert_pipeline_data_channel_completeness().
    pipeline_data_channel: PipelineDataChannel = DEFAULT_PIPELINE_DATA_CHANNEL
    pipeline_data_channel_reason: str | None = None

    # Initiative eligibility: whether this tool can be used during the initiative phase.
    # The initiative phase performs proactive cross-domain enrichment after plan execution.
    # Default: None → auto-determined from category (search/readonly = True, system = False).
    # Set explicitly to False on tools that are read-only but not useful for proactive
    # enrichment (e.g., list_calendars, get_hourly_forecast, get_route_matrix).
    initiative_eligible: bool | None = None

    # Text-search mode for the tool's free-text query parameter (if any).
    # - "literal" (default): the store matches the query as a literal text in
    #   titles/subjects/names. Passing a semantic qualifier ("medical", "urgent")
    #   would return 0 hits or false positives — see smart_planner_prompt.txt
    #   "INDEXABLE vs SEMANTIC CRITERIA" and the validator semantic-leak check.
    # - "semantic": the store performs semantic/vector search and can match
    #   conceptual qualifiers. Validator skips the semantic-leak check.
    # - "hybrid": both modes are supported. Validator skips the check.
    # Default "literal" preserves current behavior for every existing tool.
    text_search_mode: Literal["literal", "semantic", "hybrid"] = "literal"

    # Delegation returns a loop's report, not proof of its individual reads/writes.
    delegates_execution: bool = False
    # An MCP task tool's ReAct shape, resolved once by its builder (spec 2026-10-30
    # D4): True hands the loop the server's individual tools, False keeps the task.
    react_expand: bool = False
    # Resolved MCP authority from a valid per-tool choice or the selected strategy.
    # The policy stays ``confirm``; permission never establishes read trust.
    # Read by ``requires_confirmation`` and the effect gate's preapproval seam.
    approved_in_advance: bool = False

    # The adapter supplies identity; a normalized domain never replaces a server key.
    mcp_origin: Literal["admin", "user"] | None = None
    mcp_server_key: str | None = None

    # A turn's COPY only (``services/turn_catalogue``): the functional category this
    # category tool serves when the account has no provider for it. The tool stays
    # offered — « no provider is connected » is the honest answer when that source is
    # asked for — and the planner reads that it holds nothing. Never set on the
    # registry's manifest, which is every account's (ADR-390 qualification).
    unserved_category: str | None = None

    def __post_init__(self) -> None:
        """Validate the manifest."""
        if not self.name:
            raise ValueError("Tool name cannot be empty")
        if not self.agent:
            raise ValueError("Agent name cannot be empty")
        if not self.description:
            raise ValueError("Tool description cannot be empty")
        # Validate semver version (simple check)
        if not self.version or len(self.version.split(".")) != 3:
            raise ValueError(f"Invalid semver version: {self.version}")
        if self.result_reuse_ttl_seconds is not None and self.result_reuse_ttl_seconds <= 0:
            raise ValueError("result_reuse_ttl_seconds must be positive or None")


# ============================================================================
# Agent Manifest
# ============================================================================


@dataclass
class AgentManifest:
    """
    Agent manifest.

    Describes an agent and its capabilities:
    - Identity (name, description)
    - Available tools
    - Execution constraints (parallelism, timeout)
    - System prompt version

    Attributes:
        name: Unique agent name (e.g., "contact_agent")
        description: Complete description of capabilities
        tools: List of available tool names
        max_parallel_runs: Max parallel instances (1 = sequential)
        default_timeout_ms: Default timeout in milliseconds
        prompt_version: System prompt version (e.g., "v1", "v2")
        owner_team: Owning team
        version: Semver version of the agent
        updated_at: Last modification date

    Examples:
        >>> AgentManifest(
        ...     name="contact_agent",
        ...     description="Specialized Google Contacts agent",
        ...     tools=["get_contacts_tool", "create_contact_tool"],
        ...     max_parallel_runs=1,
        ...     prompt_version="v1",
        ...     version="1.0.0"
        ... )
    """

    # Identity
    name: str
    description: str
    tools: list[str]  # Tool names

    # Execution constraints
    max_parallel_runs: int = 1
    default_timeout_ms: int = DEFAULT_TOOL_TIMEOUT_MS

    # Prompt
    prompt_version: str = "v1"

    # Ownership
    owner_team: str = "Team AI"

    # Versioning
    version: str = "1.0.0"
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    # Display (optional - for UI rendering of execution steps)
    display: DisplayMetadata | None = None

    def __post_init__(self) -> None:
        """Validate the manifest."""
        if not self.name:
            raise ValueError("Agent name cannot be empty")
        if not self.description:
            raise ValueError("Agent description cannot be empty")
        if not self.tools:
            raise ValueError("Agent must have at least one tool")
        if self.max_parallel_runs < 1:
            raise ValueError("max_parallel_runs must be >= 1")
        if self.default_timeout_ms < 1:
            raise ValueError("default_timeout_ms must be >= 1")
        # Validate semver version
        if not self.version or len(self.version.split(".")) != 3:
            raise ValueError(f"Invalid semver version: {self.version}")


# ============================================================================
# Tool Category Inference
# ============================================================================


def infer_tool_category(tool_name: str) -> ToolCategory:
    """Infer a tool category from its name, falling back to ``"readonly"``.

    Public contract, unchanged: a THIRD-PARTY tool names itself however it
    likes, and the safe default is the right answer there — ADR-255 keeps the
    server's own annotations able to TIGHTEN this, never to loosen it.

    Native manifests never use name inference: the boot guard requires every
    native tool to declare its category (ADR-256 amendment 2026-11-30 (c)).

    Args:
        tool_name: Tool name to analyse.

    Returns:
        The inferred category, or ``"readonly"`` when no convention applies.
    """
    return infer_tool_category_or_none(tool_name) or "readonly"


def infer_tool_category_or_none(tool_name: str) -> ToolCategory | None:
    """
    Infer a third-party tool category from its name using historical conventions.

    Returns ``None`` — rather than a safe-looking default — when no convention
    applies. Only third-party manifests may use this inference; natives declare
    their categories. Historically, 17 native manifests out of 96 landed on the
    default, and four of them wrote data (ADR-256).

    Convention-based inference (2026-01 unified architecture):
    - get_* → search (unified data retrieval with full details)
    - search_* → search (legacy, same behavior)
    - list_* → search (legacy, same behavior)
    - *_details* → search (legacy, same behavior)
    - create_* → create
    - update_* → update
    - delete_* → delete
    - send_* → send
    - System tools → system
    - External readonly tools (weather, wikipedia) → readonly

    Args:
        tool_name: Tool name to analyze

    Returns:
        Inferred ToolCategory

    Examples:
        >>> infer_tool_category("get_emails_tool")
        'search'
        >>> infer_tool_category("get_contacts_tool")
        'search'
        >>> infer_tool_category("create_event_tool")
        'create'
        >>> infer_tool_category("get_weather_tool")
        'readonly'
    """
    name_lower = tool_name.lower()

    # Strip MCP prefix before analysis (mcp_{server}_{real_tool_name})
    # Server names can contain underscores (e.g., "google_flights").
    # Strategy: try matching known action prefixes from the end of the name.
    if name_lower.startswith("mcp_"):
        # Remove "mcp_" prefix, then check if remainder contains an action prefix
        without_mcp = name_lower[4:]  # "excalidraw_create_view", "google_flights_search_flights"
        for prefix in (
            "create_",
            "update_",
            "modify_",
            "delete_",
            "remove_",
            "send_",
            "reply_",
            "forward_",
            "get_",
            "search_",
            "list_",
        ):
            idx = without_mcp.find(f"_{prefix}")
            if idx >= 0:
                name_lower = without_mcp[idx + 1 :]  # "create_view", "search_flights"
                break
        else:
            # No known action prefix found — use last segment after server name
            parts = without_mcp.split("_", 1)
            if len(parts) >= 2:
                name_lower = parts[1]  # Best effort

    # System tools (check first - highest priority)
    if tool_name in SYSTEM_TOOL_NAMES:
        return "system"

    # CRUD tools (check before get_* to avoid confusion)
    if name_lower.startswith("create_") or name_lower.startswith("add_"):
        return "create"

    if name_lower.startswith("update_") or name_lower.startswith("modify_"):
        return "update"

    if name_lower.startswith("delete_") or name_lower.startswith("remove_"):
        return "delete"

    # Send tools (send, reply, forward)
    if (
        name_lower.startswith("send_")
        or name_lower.startswith("reply_")
        or name_lower.startswith("forward_")
    ):
        return "send"

    # External readonly tools (weather, wikipedia, perplexity - no user data)
    external_readonly_patterns = ("weather", "wikipedia", "perplexity")
    if any(pattern in name_lower for pattern in external_readonly_patterns):
        return "readonly"

    # Unified search category: get_*, search_*, list_*, *_details*
    # All data retrieval operations are now unified under "search"
    if (
        name_lower.startswith("get_")
        or name_lower.startswith("search_")
        or name_lower.startswith("list_")
        or "_details" in name_lower
    ):
        return "search"

    # No convention applies to this third-party name; the caller owns the fallback.
    return None


def is_third_party_tool(manifest: object) -> bool:
    """Whether a manifest is a third-party (MCP) tool's rather than the native catalogue's.

    Either mark suffices: the origin every MCP manifest builder stamps
    (``mcp_origin``), or the ``mcp_`` prefix its adapters give a name. An
    operator's alias may drop the prefix, and a builder call may omit the origin.
    The prefix constant is "mcp", so the separator is spelled out: a native
    ``mcpsomething_tool`` is no third party.

    Args:
        manifest: A tool manifest, or any object carrying its fields.

    Returns:
        True for a third-party (MCP) tool.
    """
    if getattr(manifest, "mcp_origin", None) is not None:
        return True
    return str(getattr(manifest, "name", "")).startswith(f"{MCP_TOOL_NAME_PREFIX}_")


def describes_its_answer(manifest: ToolManifest) -> bool:
    """Whether a plan can name a field of this tool's answer (ADR-390 amendment 2026-12-12).

    A pipeline plan passes a FIELD of an earlier answer, and only a declared field can
    be named. A native tool declares its outputs; a task that drives its MCP server
    itself reads its answers step by step. An MCP tool declares fields when its server
    (``outputSchema``) or its platform declared a schema naming some: its outputs go
    beyond the bare ``result`` root. Whichever server it is — the person's own, a
    platform's or the instance's — the rule is this one.

    Args:
        manifest: A tool manifest of the turn's catalogue.

    Returns:
        False only for an MCP tool whose answer no declaration describes.
    """
    if not is_third_party_tool(manifest) or manifest.delegates_execution:
        return True
    return any(output.path != FIELD_RESULT for output in manifest.outputs)


def undescribed_domains(manifests: Iterable[ToolManifest]) -> frozenset[str]:
    """The domains offering a tool whose answer no declaration describes.

    Args:
        manifests: The turn's catalogue.

    Returns:
        Each such tool's domain (its agent's, ``mcp_<server>`` for a server's tools).
    """
    return frozenset(
        manifest.agent.removesuffix("_agent")
        for manifest in manifests
        if not describes_its_answer(manifest)
    )


def _read_category_problems(native: Iterable[object]) -> list[str]:
    """Find native read policies whose declared category is not a read.

    Context tools may declare ``system``; no name convention decides what a
    tool does. This mirrors the acting-policy rule (ADR-256).

    Args:
        native: Native manifests, with third-party tools already filtered out.

    Returns:
        Sorted descriptions of every inconsistent read declaration.
    """
    problems: list[str] = []
    for manifest in native:
        category = getattr(manifest, "tool_category", None)
        if getattr(manifest, "mutation_policy", None) != "read" or category is None:
            continue
        name = str(getattr(manifest, "name", "<unnamed>"))
        if category in DATA_READ_CATEGORIES or (name in SYSTEM_TOOL_NAMES and category == "system"):
            continue
        problems.append(f"{name}: declares read but its category is {category}")
    return sorted(problems)


def assert_tool_category_completeness(manifests: Iterable[Any]) -> None:
    """Require every native category and consistency with a declared read policy.

    Called from ``init_agent_registry`` after ``initialize_catalogue``, so the
    guard reads the loaded manifests. A naming convention never substitutes
    for a native declaration. Third-party tools are exempt through
    :func:`is_third_party_tool`, including aliases with no ``mcp_`` prefix.

    Args:
        manifests: Tool manifests currently registered in the catalogue.

    Raises:
        AssertionError: Naming every missing category and every read policy
            outside ``DATA_READ_CATEGORIES`` (or ``system`` for context tools).
    """
    native = [manifest for manifest in manifests if not is_third_party_tool(manifest)]
    undeclared = sorted(
        str(getattr(m, "name", "<unnamed>"))
        for m in native
        if getattr(m, "tool_category", None) is None
    )
    inconsistent_reads = _read_category_problems(native)
    problems: list[str] = []
    if undeclared:
        problems.append(
            f"{len(undeclared)} tool manifest(s) declare no tool_category: "
            f"{', '.join(undeclared)}. Every native tool must declare its category; "
            "a naming convention is not a declaration. See "
            "src/domains/agents/registry/catalogue.py."
        )
    if inconsistent_reads:
        problems.append(
            f"{len(inconsistent_reads)} read category problem(s): "
            f"{'; '.join(inconsistent_reads)}. A read policy requires search or readonly; "
            "only SYSTEM_TOOL_NAMES may declare system instead."
        )
    if problems:
        raise AssertionError(" ".join(problems))


def _policy_contradiction_problems(name: str, policy: Any, hitl_required: bool) -> list[str]:
    """Problems visible from the policy VALUE alone, before any exemption.

    Checked first and for every manifest, because a tool that already asks the
    user cannot be a read whatever its category says — which is exactly
    ``delegate_to_sub_agent_tool``, declared read-only and carrying
    ``hitl_required=True``.

    Args:
        name: Tool name, for the message.
        policy: Declared ``mutation_policy`` (may be None or unknown).
        hitl_required: The manifest's pre-execution HITL flag.

    Returns:
        Zero or more problem descriptions.
    """
    if policy is not None and policy not in MUTATION_POLICIES:
        return [f"{name}: unknown mutation_policy {policy!r}"]
    if hitl_required and policy == "draft":
        # The measured invariant (test_hitl_required_consistency): the draft IS
        # the confirmation, so a pre-execution card asks the user twice.
        return [f"{name}: draft policy with hitl_required=True (asks the user twice)"]
    return []


def _policy_declaration_problems(name: str, policy: Any, reason: Any, category: str) -> list[str]:
    """Problems in what the manifest declares for its category.

    Args:
        name: Tool name, for the message.
        policy: Declared ``mutation_policy`` (already known to be valid or None).
        reason: Declared ``mutation_policy_reason``.
        category: Effective tool category.

    Returns:
        Zero or more problem descriptions.
    """
    if category in POLICY_EXEMPT_CATEGORIES:
        if policy in ACTING_POLICIES:
            return [f"{name}: search tool declares an acting policy ({policy})"]
        return []
    if policy is None:
        return [f"declare no mutation_policy: {name}"]
    problems: list[str] = []
    if policy == "read" and category in MUTATING_CATEGORIES:
        problems.append(f"{name}: declares read but its category ({category}) acts")
    if (
        policy in ACTING_POLICIES
        and category not in MUTATING_CATEGORIES
        and name not in ACTING_WITHOUT_MUTATING_CATEGORY
    ):
        problems.append(
            f"{name}: acts ({policy}) but its category ({category}) does not say so; "
            "declare the category of its act, or why it changes no data in "
            "ACTING_WITHOUT_MUTATING_CATEGORY"
        )
    if policy in POLICIES_REQUIRING_REASON and not str(reason or "").strip():
        problems.append(f"{name}: policy {policy} without a reason")
    return problems


def assert_mutation_policy_completeness(manifests: Iterable[Any]) -> None:
    """Assert every NATIVE manifest carries the confirmation it owes (ADR-263).

    The rules live in :func:`_policy_contradiction_problems` and
    :func:`_policy_declaration_problems`; this function walks the catalogue and
    reports EVERY offender at once, so an operator facing a boot refusal sees
    the whole list rather than the first line of it.

    Called from ``init_agent_registry`` right after the catalogue is loaded,
    like :func:`assert_tool_category_completeness` — never from
    ``run_failfast_validations``, which runs before any manifest is registered
    and would validate an empty registry and pass forever (ADR-085 placement).

    Third-party MCP tools are exempt BY CONSTRUCTION: their policy is ``confirm``
    whatever they declare (``derive_mcp_mutation_policy``), never asserted,
    because a third party names and annotates its tools as it wants (ADR-255).
    They are recognised by :func:`is_third_party_tool`.

    Args:
        manifests: Tool manifests currently registered in the catalogue.

    Raises:
        AssertionError: Listing every offending manifest and rule.
    """
    problems: list[str] = []
    for manifest in manifests:
        name = str(getattr(manifest, "name", "<unnamed>"))
        if is_third_party_tool(manifest):
            continue
        policy = getattr(manifest, "mutation_policy", None)
        hitl_required = bool(
            getattr(getattr(manifest, "permissions", None), "hitl_required", False)
        )
        problems.extend(_policy_contradiction_problems(name, policy, hitl_required))
        if policy is not None and policy not in MUTATION_POLICIES:
            # Vocabulary already reported; the declaration rules below would
            # only add noise about a value that means nothing.
            continue
        # Defensive like its sibling assert: this runs at boot over whatever
        # the catalogue holds, and a guard that raises on an odd shape reports
        # nothing at all.
        declared_category = getattr(manifest, "tool_category", None)
        category = declared_category or "readonly"
        problems.extend(
            _policy_declaration_problems(
                name,
                policy,
                getattr(manifest, "mutation_policy_reason", None),
                category,
            )
        )

    if problems:
        raise AssertionError(
            f"{len(problems)} mutation policy problem(s): "
            + "; ".join(sorted(problems))
            + ". A non-read-only tool must SAY what confirmation it owes — declaring "
            "nothing is how 13 tools came to run unconfirmed in both execution modes. "
            "See MutationPolicy in src/domains/agents/registry/catalogue.py."
        )


def _pipeline_channel_problems(name: str, manifest: Any) -> list[str]:
    """What is wrong with one manifest's pipeline data channel declaration.

    Args:
        name: The manifest's name, for the report.
        manifest: Whatever the catalogue holds, read defensively.

    Returns:
        Zero or more problems, one sentence each.
    """
    channel = getattr(manifest, "pipeline_data_channel", DEFAULT_PIPELINE_DATA_CHANNEL)
    reason = str(getattr(manifest, "pipeline_data_channel_reason", None) or "").strip()
    if channel not in PIPELINE_DATA_CHANNELS:
        return [f"{name}: unknown pipeline_data_channel {channel!r}"]
    if channel == DEFAULT_PIPELINE_DATA_CHANNEL:
        return [f"{name}: a pipeline_data_channel_reason with nothing to justify"] if reason else []
    problems = [] if reason else [f"{name}: pipeline_data_channel={channel!r} without a reason"]
    if getattr(manifest, "mutation_policy", None) in ACTING_POLICIES:
        problems.append(
            f"{name}: an acting tool's data never reaches the data block, so "
            f"pipeline_data_channel={channel!r} decides nothing"
        )
    return problems


def assert_pipeline_data_channel_completeness(manifests: Iterable[Any]) -> None:
    """Assert every tool keeping its data out of the pipeline's data block says why (ADR-347).

    A read tool's ``structured_data`` reaches the pipeline's response model
    through its step's data block unless the manifest declares another
    channel. A declaration silences that channel for the tool, so it carries a
    written reason; a reason with no declaration, an unknown channel and a
    declaration on an acting tool (whose data the block never carries) are
    refused as well. Every offender is reported at once.

    Called from ``init_agent_registry`` once the catalogue is loaded, beside
    :func:`assert_mutation_policy_completeness` and for the same reason
    (ADR-085 placement).

    Args:
        manifests: Tool manifests currently registered in the catalogue.

    Raises:
        AssertionError: Listing every offending manifest.
    """
    problems = [
        problem
        for manifest in manifests
        for problem in _pipeline_channel_problems(
            str(getattr(manifest, "name", "<unnamed>")), manifest
        )
    ]
    if problems:
        raise AssertionError(
            f"{len(problems)} pipeline data channel problem(s): "
            + "; ".join(sorted(problems))
            + ". A read tool keeping its data out of the response's data block must say why."
        )


def get_tool_category_or_none(manifest: ToolManifest) -> ToolCategory | None:
    """Read a declared category, allowing name inference for third-party tools only.

    A missing native declaration returns None and is refused at boot. Nothing
    outside this module infers a category from a name (ADR-256).

    Args:
        manifest: Tool manifest.

    Returns:
        The declared category, a third-party name's category, or None.
    """
    if manifest.tool_category is not None:
        return manifest.tool_category
    if is_third_party_tool(manifest):
        return infer_tool_category_or_none(manifest.name)
    return None


def get_tool_category(manifest: ToolManifest) -> ToolCategory:
    """
    Read a category; only third-party manifests may infer it from their name.

    Args:
        manifest: Tool manifest

    Returns:
        Declared or third-party inferred category, else ``"readonly"``. The boot
        guard rejects native manifests with no declaration before they can run.
    """
    return get_tool_category_or_none(manifest) or "readonly"


def is_system_tool(tool_name: str) -> bool:
    """Check if tool is a system tool that should always be included."""
    return tool_name in SYSTEM_TOOL_NAMES


# Categories that are safe for initiative phase (read-only actions)
READ_ONLY_CATEGORIES: frozenset[ToolCategory] = frozenset({"search", "readonly", "system"})


def is_initiative_eligible(manifest: ToolManifest) -> bool:
    """Check if a tool is eligible for the initiative phase.

    Initiative performs proactive cross-domain enrichment. Eligible tools are
    read-only AND useful for proactive enrichment (not structural/utility tools).

    Resolution order:
    1. Pipeline execution and a known read effect are required.
    2. Explicit ``manifest.initiative_eligible`` (if set).
    3. Category-based default: search/readonly → True, system → False.

    Args:
        manifest: Tool manifest to check.

    Returns:
        True if the tool can be used during initiative phase.
    """
    # The MODE comes first, ahead of every preference: the initiative node runs
    # inside the pipeline, so a tool the pipeline cannot execute has nothing to
    # do in the catalogue it offers a model — proposing it is ADR-249's invented
    # dead end. A capability outranks a flag, so an explicit `True` cannot grant
    # what the pipeline is unable to run.
    #
    # Structural on purpose: `run_python_tool` already declared
    # `initiative_eligible=False`, and that is a per-manifest MEMORY the second
    # ReAct-only tool would have to repeat. The initiative node is one of four
    # readers that do not apply `manifests_for_mode`; this is what makes that
    # safe rather than lucky.
    if not manifest_allows_mode(manifest, EXECUTION_MODE_PIPELINE):
        return False
    # Permission cannot make a write or an unknown effect safe for initiative.
    if tool_effect(manifest) != "read":
        return False
    # Explicit override takes priority
    if manifest.initiative_eligible is not None:
        return manifest.initiative_eligible
    # Auto-determine from category: system tools are never initiative-eligible
    return get_tool_category(manifest) in DATA_READ_CATEGORIES


ToolEffect = Literal["read", "write", "unknown"]


def tool_effect(manifest: ToolManifest) -> ToolEffect:
    """Classify effects from owned declarations, never third-party spelling.

    Third-party hints may declare a write, but cannot establish read trust.
    Confirmation choices authorize execution; they do not change this fact.
    A native tool whose effect is decided inside the call (``EFFECT_DECIDED_INSIDE``)
    is unknown whatever its category says: nobody can tell, at plan time, whether
    its task reads or acts.
    """
    if manifest.name in EFFECT_DECIDED_INSIDE:
        return "unknown"
    if manifest.tool_category in MUTATING_CATEGORIES:
        return "write"
    if is_third_party_tool(manifest) or manifest.tool_category not in READ_ONLY_CATEGORIES:
        return "unknown"
    return "read"


def is_read_only_tool(manifest: ToolManifest) -> bool:
    """Check if a tool is read-only (safe for initiative phase).

    Read-only tools cannot modify user data. They include:
    - search: get_emails, get_contacts, get_events, etc.
    - readonly: weather, wikipedia, perplexity
    - system: context tools

    Write tools (create, update, delete, send) are excluded.

    Args:
        manifest: Tool manifest to check.

    Returns:
        True if the tool only reads data.
    """
    return tool_effect(manifest) == "read"


# ============================================================================
# Exceptions
# ============================================================================


class CatalogueError(Exception):
    """Base exception for catalogue errors."""

    pass


def manifests_for_mode(manifests: Iterable[Any], mode: str) -> list[Any]:
    """Keep the manifests allowed in one execution mode (ADR-249).

    A restriction that lived only in the tool's own refusal would let the
    planner SEE a tool it cannot run, plan a step with it, and be refused at
    execution — an invented dead end. Every reader of the manifest list applies
    this filter, which is why it has exactly one implementation.

    Fails OPEN: a manifest with no declared modes (older, third-party) is kept.

    Args:
        manifests: Tool manifests to filter.
        mode: ``EXECUTION_MODE_PIPELINE`` or ``EXECUTION_MODE_REACT``.

    Returns:
        The manifests this mode may use, in order.
    """
    return [manifest for manifest in manifests if manifest_allows_mode(manifest, mode)]


def manifest_allows_mode(manifest: Any, mode: str) -> bool:
    """Whether ONE manifest may be used in one execution mode.

    The single implementation of the rule, read by the list filter above and by
    :func:`is_initiative_eligible` — two questions, one answer, so they cannot
    drift apart.

    Fails OPEN: a manifest with no declared modes (older, third-party) is
    allowed everywhere.

    Args:
        manifest: The tool manifest.
        mode: ``EXECUTION_MODE_PIPELINE`` or ``EXECUTION_MODE_REACT``.

    Returns:
        True when the mode may run it.
    """
    modes = getattr(manifest, "execution_modes", None)
    return not modes or mode in modes


class ToolManifestNotFound(CatalogueError):
    """Tool manifest not found."""

    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        super().__init__(f"Tool manifest not found: {tool_name}")


class ToolManifestAlreadyRegistered(CatalogueError):
    """Tool manifest already registered."""

    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        super().__init__(f"Tool manifest already registered: {tool_name}")


class AgentManifestAlreadyRegistered(CatalogueError):
    """Agent manifest already registered."""

    def __init__(self, agent_name: str) -> None:
        self.agent_name = agent_name
        super().__init__(f"Agent manifest already registered: {agent_name}")

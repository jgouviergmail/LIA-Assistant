"""
Initiative Node — Post-execution proactive enrichment.

Evaluates execution results and decides whether read-only complementary
actions would meaningfully enrich the response. 100% prompt-driven.

The node follows this flow:
1. Feature flag + iteration budget checks (instant short-circuit)
2. Structural pre-filter: are adjacent read-only tools available?
3. Memory + interests loading (parallel, for user-aware decisions)
4. LLM evaluation (structured output: actions + optional suggestion)
5. Read-only validation (defense in depth), then the follow-up chips' call started beside
   the answer (``services/streaming/followup_call``, ADR-062 amendment 2026-12-26)
6. Execution via execute_plan_parallel (reuse existing infrastructure)
7. State merge (agent_results, registry, suggestion)

As a native LangGraph node, token tracking and debug panel attribution
are handled automatically via the graph's callbacks and
``enrich_config_with_node_metadata``. No manual consolidation needed.

Phase: ADR-062 — Agent Initiative Phase + MCP Iterative Support
Created: 2026-03-24
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Any

import structlog
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import (
    DEFAULT_USER_DISPLAY_TIMEZONE,
    INITIATIVE_MEMORY_LIMIT,
    INITIATIVE_MEMORY_MIN_SCORE,
    INITIATIVE_SUMMARY_MAX_FIELDS,
    INITIATIVE_SUMMARY_MAX_STEPS,
    NODE_INITIATIVE,
    STATE_KEY_INITIATIVE_ITERATION,
    STATE_KEY_INITIATIVE_RESULTS,
    STATE_KEY_INITIATIVE_SKIPPED_REASON,
    STATE_KEY_INITIATIVE_SUGGESTION,
)
from src.core.i18n import get_language_name, resolve_language
from src.core.llm_config_helper import get_llm_config_for_agent, llm_call_timeout_seconds
from src.core.mail_reply_state import REPLY_STATE_KEY, reply_state_text
from src.core.prompt_layout import single_call_messages
from src.core.run_config import run_id_of
from src.core.tool_outcome import step_words_key
from src.domains.agents.constants import (
    STATE_KEY_AGENT_RESULTS,
    STATE_KEY_CURRENT_TURN_ID,
    STATE_KEY_EXECUTION_PLAN,
    AgentResultStatus,
)
from src.domains.agents.context.runtime_context import (
    runtime_owner_identity,
    runtime_user_id_str,
)
from src.domains.agents.data_registry.merge import merge_registry_items
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.initiative_plan import (
    _build_initiative_plan,
    _validate_read_only,
)
from src.domains.agents.nodes.initiative_prompt_parts import (
    card_fields_by_meaning,
    is_technical_field,
    list_preview,
    step_summary,
    truncate_text,
)
from src.domains.agents.nodes.initiative_prompt_parts import (
    format_interests as _format_interests,
)
from src.domains.agents.nodes.initiative_prompt_parts import (
    format_memory_facts as _format_memory_facts,
)
from src.domains.agents.nodes.initiative_prompt_parts import (
    format_tools_for_prompt as _format_tools_for_prompt,
)

# InitiativeAction is re-exported on purpose: initiative_plan and the test
# suite import it from HERE (its historical home). The `as` idiom marks the
# intentional re-export for Ruff.
from src.domains.agents.nodes.initiative_schemas import (
    InitiativeAction as InitiativeAction,
)
from src.domains.agents.nodes.initiative_schemas import (
    InitiativeDecision,
    InitiativeDecisionWithCategory,
)
from src.domains.agents.nodes.initiative_semantic_bridges import build_semantic_candidate_lines
from src.domains.agents.prompts import get_current_datetime_context
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY, home_domain
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.services.streaming.followup_call import (
    FollowupInputs,
    planned_checks,
    start_followup_call,
)
from src.domains.agents.sms.state_policy import guard_sms_state
from src.domains.shared.extraction_targets import is_synthetic_message
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.observability.decorators import track_metrics
from src.infrastructure.observability.metrics_agents import (
    agent_node_duration_seconds,
    agent_node_executions_total,
)
from src.infrastructure.observability.tracing import trace_node
from src.infrastructure.owner_identity import owner_identity_block

logger = structlog.get_logger(__name__)

# Fields to exclude from payload extraction (internal/technical, not useful for LLM)
_EXCLUDE_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "etag",
        "kind",
        "selfLink",
        "iCalUID",
        "htmlLink",
        "creator",
        "organizer",
        "metadata",
        "raw",
        "_raw",
        "meta",
        "_meta",
        "index",
        "_index",
        "resourceName",
        "status",
        "colorId",
        "reminders",
        "sequence",
        "updated",
        "created",
        "photos",
        "coverPhotos",
        "memberships",
        "sources",
        "objectType",
        "polyline",
        "encoded_polyline",
        "steps",
    }
)

# =============================================================================
# Pydantic Schemas (Structured Output)
# =============================================================================


# =============================================================================
# Helpers
# =============================================================================


def _extract_run_id(config: RunnableConfig) -> str:
    """The turn's run id (``unknown`` when the config carries none)."""
    return run_id_of(config, "unknown")


def _extract_domains(state: MessagesState) -> list[str]:
    """Extract domain names from QueryIntelligence in state.

    Handles both dataclass (runtime) and dict (checkpoint restoration) formats.
    """
    qi = state.get("query_intelligence")
    if qi is None:
        return []
    # Dataclass: attribute access
    domains = getattr(qi, "domains", None)
    # Dict fallback (checkpoint serialization)
    if domains is None and isinstance(qi, dict):
        domains = qi.get("domains")
    return domains if isinstance(domains, list) else []


def _extract_original_query(state: MessagesState) -> str:
    """Extract the user's original query from state messages."""
    messages = state.get("messages", [])
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage) and isinstance(msg.content, str):
            if not is_synthetic_message(msg):
                return msg.content
    return ""


def _manifest_domain(manifest: Any) -> str:
    """Extract the owning domain name from a tool manifest.

    Args:
        manifest: Tool manifest with an ``agent`` attribute (e.g. "places_agent").

    Returns:
        The domain its agent lives in, or "unknown".
    """
    agent = getattr(manifest, "agent", None)
    return home_domain(str(agent)) if agent else "unknown"


def _unserved_categories() -> frozenset[str]:
    """The provider categories the turn's catalogue marks unserved (ADR-390 qualification).

    Returns:
        The ``unserved_category`` of every tool the turn offers marked so; empty when every
        provider category is served or the account's connectors are unknown.
    """
    from src.core.context import get_request_tool_manifests

    return frozenset(
        m.unserved_category for m in get_request_tool_manifests() if m.unserved_category
    )


def _suggestion_category_block(unserved: frozenset[str]) -> str:
    """The question of the suggestion's provider category, asked only when one is unserved.

    It lists every provider category and never says which one is unserved: told, the model
    named another category to keep its suggestion (ADR-062 amendment 2026-12-26 (b)). With
    every category served the prompt and its schema are the ones measured without it.

    Args:
        unserved: The turn's unserved provider categories.

    Returns:
        The block for the decision prompt's dynamic context, or "" when nothing is unserved.
    """
    if not unserved:
        return ""
    from src.domains.connectors.models import CONNECTOR_FUNCTIONAL_CATEGORIES

    text = load_prompt("initiative_suggestion_category", version="v1").format(
        categories=", ".join(sorted(CONNECTOR_FUNCTIONAL_CATEGORIES))
    )
    return "\n" + text.strip("\n") + "\n"


def _offerable_suggestion(
    decision: InitiativeDecision, unserved: frozenset[str], run_id: str
) -> str | None:
    """The decision's suggestion, withheld when its act needs a provider category unserved.

    « Shall I add it to your agenda? » with no calendar connected is a promise the next turn
    cannot keep. Only a category the turn marks unserved withholds: an absent or unknown
    category keeps the suggestion.

    Args:
        decision: The evaluation's decision.
        unserved: The turn's unserved provider categories.
        run_id: The run, for the log.

    Returns:
        The suggestion to offer, or None.
    """
    category = getattr(decision, "suggestion_category", None)
    if decision.suggestion is None or category not in unserved:
        return decision.suggestion
    logger.info(
        "initiative_suggestion_withheld",
        category=category,
        reason="category_unserved",
        run_id=run_id,
    )
    with suppress(Exception):
        from src.infrastructure.observability.metrics_initiative import (
            initiative_suggestions_withheld_total,
        )

        initiative_suggestions_withheld_total.labels(category=category).inc()
    return None


def _get_adjacent_read_only_manifests(
    executed_domains: list[str],
) -> list[Any]:
    """Get read-only tools from domains adjacent to execution results.

    Uses DomainConfig.related_domains to find adjacent domains,
    then filters for read-only tools only. This is a structural
    pre-filter (capability check), not a semantic decision.

    A category tool no provider of the account serves stays in the turn's catalogue,
    marked ``unserved_category``, so that a request for that source is answered « no
    provider is connected » (ADR-390 qualification). A proactive check of it could only
    say that: it is never offered here (ADR-062 amendment 2026-12-26 (b); measured, the
    evaluation planned a check of an unconnected calendar in five decisions out of six).

    Args:
        executed_domains: Domains that were used in the execution plan.

    Returns:
        Read-only tool manifests from adjacent domains that the account's providers serve.
    """
    from src.core.context import get_request_tool_manifests
    from src.domains.agents.registry.catalogue import is_initiative_eligible

    # Collect CROSS-DOMAIN targets: domains ADJACENT to executed ones but NOT
    # the executed domains themselves. The initiative's purpose is to check OTHER
    # domains for implications — re-checking executed domains wastes tokens and
    # produces low-value actions (data already in execution_summary).
    executed_set = set(executed_domains)
    target_domains: set[str] = set()
    # Forward: related domains of executed ones
    for domain_name in executed_domains:
        config = DOMAIN_REGISTRY.get(domain_name)
        if config:
            target_domains.update(config.related_domains)
    # Reverse: domains that declare executed ones as related
    for domain_name, config in DOMAIN_REGISTRY.items():
        if any(ed in config.related_domains for ed in executed_domains):
            target_domains.add(domain_name)
    # Exclude already-executed domains (cross-domain only)
    target_domains -= executed_set

    manifests = get_request_tool_manifests()

    return [
        m
        for m in manifests
        if is_initiative_eligible(m)
        and _manifest_domain(m) in target_domains
        and m.unserved_category is None
    ]


def _build_semantic_context(
    executed_domains: list[str],
    adjacent_manifests: list[Any],
) -> tuple[str, str]:
    """Build semantic type context for the initiative prompt.

    Reuses the SemanticExpansionService TypeRegistry (the same ontology the
    planner relies on for cross-domain linking) to give the initiative LLM
    explicit bridges instead of forcing it to infer every connection alone.

    Args:
        executed_domains: Domains used in the execution plan this turn.
        adjacent_manifests: Read-only tool manifests from adjacent domains.

    Returns:
        Tuple ``(semantic_dependencies, connection_candidates)``:

        - ``semantic_dependencies``: cross-domain type map over executed +
          adjacent domains whose consumers are only the adjacent tools offered
          here (native semantics lot 6), without Jinja2 patterns — initiative
          actions use literal values.
        - ``connection_candidates``: directional bridges pre-computed from
          the registry — types PROVIDED by the executed domains that are
          CONSUMED by adjacent read-only tools actually available this turn.
          This removes the hardest inference step (spotting the bridge) from
          the LLM, which only has to judge concrete user value.

        Both degrade gracefully to neutral fallback strings when semantic
        linking is disabled or the registry fails — never an exception.
    """
    from src.core.constants import (
        SEMANTIC_CANDIDATES_MAX_LINES,
        SEMANTIC_CANDIDATES_NONE,
        SEMANTIC_DEPS_NO_CROSS_DOMAIN,
    )

    if not settings.semantic_linking_enabled:
        return SEMANTIC_DEPS_NO_CROSS_DOMAIN, SEMANTIC_CANDIDATES_NONE

    dependencies = SEMANTIC_DEPS_NO_CROSS_DOMAIN
    candidates = SEMANTIC_CANDIDATES_NONE
    try:
        from src.domains.agents.semantic.expansion_service import (
            generate_semantic_dependencies_for_prompt,
            get_expansion_service,
        )

        adjacent_domains = sorted({_manifest_domain(m) for m in adjacent_manifests} - {"unknown"})
        # The executed domains provide the values; the hints cite only the tools the
        # initiative is offered (lot 6): a writer it can never call is noise, not a lead.
        dependencies = generate_semantic_dependencies_for_prompt(
            [*executed_domains, *adjacent_domains],
            include_jinja2_patterns=False,
            offered_consumers={manifest.name for manifest in adjacent_manifests},
        )

        registry = get_expansion_service().registry
        lines = build_semantic_candidate_lines(registry, executed_domains, adjacent_manifests)
        if len(lines) > SEMANTIC_CANDIDATES_MAX_LINES:
            dropped = len(lines) - SEMANTIC_CANDIDATES_MAX_LINES
            lines = lines[:SEMANTIC_CANDIDATES_MAX_LINES]
            lines.append(f"(+{dropped} more candidate types omitted)")
        if lines:
            candidates = "\n".join(lines)

        logger.debug(
            "initiative_semantic_context_built",
            executed_domains=executed_domains,
            adjacent_domains=adjacent_domains,
            candidate_count=len(lines),
        )
    except Exception as exc:
        logger.warning("initiative_semantic_context_failed", error=str(exc))

    return dependencies, candidates


async def _load_memory_facts(user_id: str, execution_summary: str) -> list[str] | None:
    """Load semantically relevant memory facts for initiative context."""
    if not user_id:
        return None
    try:
        from src.domains.agents.middleware.memory_injection import get_memory_facts_for_query

        return await get_memory_facts_for_query(
            user_id=user_id,
            query=execution_summary,
            limit=INITIATIVE_MEMORY_LIMIT,
            min_score=INITIATIVE_MEMORY_MIN_SCORE,
        )
    except Exception as exc:
        logger.warning("initiative_memory_load_failed", error=str(exc))
        return None


async def _load_user_interests(user_id: str) -> dict[str, Any]:
    """Load user interest profile for initiative context."""
    try:
        from src.domains.interests.services import get_user_interest_profile

        return await get_user_interest_profile(user_id)
    except Exception as exc:
        logger.debug("initiative_interests_load_failed", error_type=type(exc).__name__)
        return {"interests": [], "enabled": False}


def _meta_value(meta: object, key: str) -> str | None:
    """A registry item's meta field, whether the meta is a dict or a ``RegistryItemMeta``."""
    value = meta.get(key) if isinstance(meta, dict) else getattr(meta, key, None)
    return value if isinstance(value, str) and value else None


def _card_summary(payload: dict[str, Any], tool_name: str | None) -> str:
    """One card for the evaluator: by the meaning its producer declares, else its raw fields.

    Where an e-mail stands in its conversation is said FIRST (ADR-379). A card is read by
    the fields its producer declares (ADR-062 amendment 2026-12-07) when they say what the
    card is (a title, a body, a name) or say at least as much as its raw fields; otherwise
    — a producer declaring only an id, a dynamic MCP card — it keeps its first readable
    payload fields, so the meaning never says less than before.
    """
    parts: list[str] = []
    if reply_line := reply_state_text(payload.get(REPLY_STATE_KEY)):
        parts.append(reply_line)
    raw = _raw_fields(payload)[: max(0, INITIATIVE_SUMMARY_MAX_FIELDS - len(parts))]
    producer = available_manifest(tool_name) if tool_name else None
    declared = card_fields_by_meaning(payload, producer)
    if declared.parts and (declared.readable or len(declared.parts) >= len(raw)):
        return "; ".join([*parts, *declared.parts])
    return "; ".join([*parts, *raw])


def _raw_fields(payload: dict[str, Any]) -> list[str]:
    """A card's readable payload fields, technical ones excluded, nested objects skipped."""
    parts: list[str] = []
    for key, val in payload.items():
        if is_technical_field(key, _EXCLUDE_FIELDS) or val is None:
            continue
        if isinstance(val, str):
            parts.append(f"{key}: {truncate_text(val)}")
        elif isinstance(val, (int, float, bool)):
            parts.append(f"{key}: {val}")
        elif isinstance(val, list) and val:
            # Compact list preview (e.g., attendees, names); dicts are skipped.
            parts.append(f"{key}: {list_preview(val)}")
    return parts


def _format_execution_summary(
    agent_results: dict[str, Any],
    registry: dict[str, Any] | None = None,
    current_turn_id: int | None = None,
) -> str:
    """Format execution results for initiative LLM evaluation.

    Combines agent_results (status + tool summaries) with registry data
    (actual structured content like weather details, event names, contact
    info). The registry is the primary source of rich data when tools use
    registry_enabled=True (step_results only contain short summaries).

    Args:
        agent_results: Dict of composite_key → AgentResult-like dicts.
        registry: Current turn registry items (RegistryItem dicts).
        current_turn_id: Current turn ID to filter agent_results by turn.

    Returns:
        Human-readable summary with enough detail for cross-domain reasoning.
    """
    sections: list[str] = []

    # 1. Extract from registry (rich data: weather details, event names, etc.)
    if registry:
        for _item_id, item in registry.items():
            # Registry items reach this node in two shapes: plain dicts in the
            # pipeline (`_execute_tool` stores `item.model_dump(mode="json")` to
            # inject turn_id/step_id into meta) and Pydantic RegistryItem objects
            # in ReAct (built in-memory by react_execute_tools). The checkpoint
            # round-trip is NO LONGER a third source — RegistryItem was added to
            # the serializer allowlist, so a resumed turn now returns the typed
            # object; before that it degraded to a dict here too.
            # Normalize both — mirrors the dual-format handling in
            # react_tool_wrapper and generate_data_for_filtering. Without this, ReAct
            # items were skipped and the summary collapsed to "No execution results.",
            # blinding the initiative LLM to the data the loop had just fetched.
            meta = item.get("meta") if isinstance(item, dict) else getattr(item, "meta", None)
            payload = (item.get("payload") if isinstance(item, dict) else None) or (
                getattr(item, "payload", None) or {}
            )
            domain = _meta_value(meta, "domain") or "unknown"
            if not isinstance(payload, dict):
                continue
            if line := _card_summary(payload, _meta_value(meta, "tool_name")):
                sections.append(f"[{domain}] {line}")

    # 2. Fallback: extract from agent_results step_results if registry is empty
    # FIX 2026-04-08: Filter by current_turn_id to prevent stale data from
    # previous turns leaking into the initiative prompt. agent_results keys
    # are prefixed with turn_id (e.g., "2:plan_executor").
    if not sections and agent_results:
        filtered_results = agent_results
        if current_turn_id is not None:
            turn_prefix = f"{current_turn_id}:"
            filtered_results = {k: v for k, v in agent_results.items() if k.startswith(turn_prefix)}

        for _composite_key, result_data in filtered_results.items():
            if not isinstance(result_data, dict):
                continue
            status = result_data.get("status", "unknown")
            agent_name = result_data.get("agent_name", "agent")

            if status == AgentResultStatus.SUCCESS.value:
                data = result_data.get("data", {})
                if isinstance(data, dict):
                    step_results = data.get("step_results") or data.get("aggregated_results") or []
                    steps = (
                        step_results[:INITIATIVE_SUMMARY_MAX_STEPS]
                        if isinstance(step_results, list)
                        else []
                    )
                    for sr in steps:
                        if not isinstance(sr, dict):
                            continue
                        # The step's words, never a result of its tool's own (ADR-074).
                        summary = step_summary(sr.get(step_words_key(sr), {}))
                        if summary:
                            sections.append(f"[{sr.get('tool_name', 'tool')}] {summary}")
            elif status == AgentResultStatus.ERROR.value:
                error = result_data.get("error", "Unknown error")
                sections.append(f"[{agent_name}] ERROR: {error}")

    return "\n".join(sections) if sections else "No execution results."


# =============================================================================
# Node
# =============================================================================


@trace_node(NODE_INITIATIVE)
@track_metrics(
    node_name=NODE_INITIATIVE,
    duration_metric=agent_node_duration_seconds,
    counter_metric=agent_node_executions_total,
)
async def initiative_node(
    state: MessagesState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Evaluate execution results and optionally enrich with read-only actions.

    Args:
        state: Current graph state with execution results.
        config: RunnableConfig with user_id, thread_id, store, callbacks.

    Returns:
        State update dict. Empty dict = pass-through (zero impact).
    """
    # ── 1. Feature flag ──────────────────────────────────────────────
    if not settings.initiative_enabled:
        return {}

    import time as _time

    run_id = _extract_run_id(config)
    _initiative_start = _time.perf_counter()
    state = await guard_sms_state(state)
    execution_mode = state.get("execution_mode", "pipeline")

    # Latency overlap: prefetch the response node's user-context injections
    # (memory, RAG, journal, portrait, psyche) concurrently with this node's
    # LLM evaluation — they depend only on the user message, never on tool
    # or initiative results. The response node pops the bundle; on any miss
    # it falls back to the identical inline fetch. Idempotent per run_id
    # (safe across pipeline initiative loop iterations).
    from src.domains.agents.services.response_context import start_response_context_prefetch

    start_response_context_prefetch(state, config, run_id)

    # ── 1b. Skip after HITL resolution (accept/refuse) ──────────────
    # When the user just approved or refused a draft or a tool confirmation,
    # running initiative is pointless — the user already made an explicit
    # decision. The result keys are set by hitl_dispatch_node and cleared later
    # by response_node, so their presence reliably indicates "we just came from
    # a HITL interaction".
    if state.get("draft_action_result") or state.get("tool_confirmation_result"):
        logger.info("initiative_skipped", reason="hitl_just_resolved", run_id=run_id)
        return {STATE_KEY_INITIATIVE_SKIPPED_REASON: "hitl_just_resolved"}

    iteration = state.get(STATE_KEY_INITIATIVE_ITERATION, 0)

    # ── 1c. Skip when a skill is driving the turn ───────────────────
    # Skills define their own deterministic output scope (plan_template +
    # references). Running initiative on top injects orthogonal domains
    # (e.g. "nearby places" during a daily briefing) that pollute the
    # skill's intended output contract and confuse the response LLM which
    # must follow the skill's formatting instructions verbatim.
    execution_plan = state.get(STATE_KEY_EXECUTION_PLAN)
    active_skill_name = (
        execution_plan.metadata.get("skill_name")
        if execution_plan is not None and getattr(execution_plan, "metadata", None)
        else None
    )
    if active_skill_name:
        logger.info(
            "initiative_skipped",
            reason="skill_active",
            skill_name=active_skill_name,
            run_id=run_id,
        )
        return {
            STATE_KEY_INITIATIVE_SKIPPED_REASON: "skill_active",
            STATE_KEY_INITIATIVE_ITERATION: iteration + 1,
        }

    # ── 2. Iteration budget ──────────────────────────────────────────
    if iteration >= settings.initiative_max_iterations:
        logger.info("initiative_skipped", reason="max_iterations", run_id=run_id)
        return {STATE_KEY_INITIATIVE_SKIPPED_REASON: "max_iterations_reached"}

    # ── 3. Extract executed domains from query_intelligence ──────────
    executed_domains = _extract_domains(state)

    # ── 4. Structural pre-filter: adjacent read-only tools exist? ────
    adjacent_manifests = _get_adjacent_read_only_manifests(executed_domains)
    logger.info(
        "initiative_prefilter",
        executed_domains=executed_domains,
        adjacent_tool_count=len(adjacent_manifests),
        run_id=run_id,
        execution_mode=execution_mode,
    )
    if not adjacent_manifests:
        return {
            STATE_KEY_INITIATIVE_SKIPPED_REASON: "no_adjacent_read_only_tools",
            STATE_KEY_INITIATIVE_ITERATION: iteration + 1,
        }

    # ── 5. Load user context (memory + interests) in parallel ────────
    user_id = runtime_user_id_str()
    user_language = resolve_language(state.get("user_language"))
    user_timezone = state.get("user_timezone", DEFAULT_USER_DISPLAY_TIMEZONE)

    agent_results = state.get(STATE_KEY_AGENT_RESULTS, {})
    current_turn_id = state.get(STATE_KEY_CURRENT_TURN_ID)
    current_registry = state.get("current_turn_registry") or state.get("registry") or {}
    execution_summary = _format_execution_summary(
        agent_results, registry=current_registry, current_turn_id=current_turn_id
    )
    original_query = _extract_original_query(state)

    memory_facts, interest_profile = await asyncio.gather(
        _load_memory_facts(str(user_id), execution_summary),
        _load_user_interests(str(user_id)),
    )

    # ── 6. Build prompt and call initiative LLM ──────────────────────
    tools_description = _format_tools_for_prompt(adjacent_manifests)
    memory_text = _format_memory_facts(memory_facts)
    interests_text = _format_interests(interest_profile)
    semantic_dependencies, connection_candidates = _build_semantic_context(
        executed_domains, adjacent_manifests
    )

    llm = get_llm(NODE_INITIATIVE)
    agent_config = get_llm_config_for_agent(settings, NODE_INITIATIVE)
    provider = agent_config.provider
    owner_identity = owner_identity_block(runtime_owner_identity())
    unserved = _unserved_categories()
    schema: type[InitiativeDecision] = (
        InitiativeDecisionWithCategory if unserved else InitiativeDecision
    )

    prompt_arguments: dict[str, object] = {
        "suggestion_category_block": _suggestion_category_block(unserved),
        "execution_summary": execution_summary,
        "available_tools": tools_description,
        "memory_facts": memory_text,
        "user_interests": interests_text,
        "semantic_dependencies": semantic_dependencies,
        "connection_candidates": connection_candidates,
        "user_language": get_language_name(user_language),
        "user_timezone": user_timezone,
        "original_query": original_query,
        "current_datetime": get_current_datetime_context(user_timezone, user_language),
        "max_actions": settings.initiative_max_actions,
        "owner_identity": owner_identity,
    }
    prompt = load_prompt("initiative_prompt", version="v1").format(**prompt_arguments)

    try:
        decision = await asyncio.wait_for(
            get_structured_output(
                llm=llm,
                messages=single_call_messages(prompt),
                schema=schema,
                provider=provider,
                node_name=NODE_INITIATIVE,
                config=config,
            ),
            timeout=llm_call_timeout_seconds(NODE_INITIATIVE),
        )
    except (TimeoutError, Exception) as exc:
        # The type, never the message: an error text can quote the turn (ADR-317).
        logger.warning("initiative_llm_failed", error_type=type(exc).__name__, run_id=run_id)
        return {STATE_KEY_INITIATIVE_ITERATION: iteration + 1}

    suggestion = _offerable_suggestion(decision, unserved, run_id)
    logger.info(
        "initiative_decision",
        should_act=decision.should_act,
        action_count=len(decision.actions),
        has_suggestion=suggestion is not None,
        reasoning_length=len(decision.reasoning),
        run_id=run_id,
        execution_mode=execution_mode,
    )

    # Prometheus: evaluation decision (dashboard 13) — non-critical
    with suppress(Exception):
        from src.infrastructure.observability.metrics_initiative import (
            initiative_duration_seconds,
            initiative_evaluations_total,
        )

        initiative_evaluations_total.labels(decision="act" if decision.should_act else "skip").inc()
        initiative_duration_seconds.observe(_time.perf_counter() - _initiative_start)

    # ── 7. The suggestion stays; the chips are written beside the answer ──
    # ADR-062 amendment 2026-12-26: nothing the answer writes reads the chips, so they leave
    # this blocking call (2.0 s earlier at the median, measured). The checks are validated
    # (read-only, defense in depth) BEFORE the chips' call starts, so that call is told
    # exactly what will run, acting or not.
    state_update: dict[str, Any] = {
        STATE_KEY_INITIATIVE_ITERATION: iteration + 1,
    }
    if suggestion:
        state_update[STATE_KEY_INITIATIVE_SUGGESTION] = suggestion
    acts = decision.should_act and bool(decision.actions)
    validated_actions = (
        _validate_read_only(
            decision.actions, adjacent_manifests, limit=settings.initiative_max_actions
        )
        if acts
        else []
    )
    await start_followup_call(
        run_id,
        FollowupInputs(
            original_query=original_query,
            execution_summary=execution_summary,
            memory_facts=memory_text,
            user_interests=interests_text,
            owner_identity=owner_identity,
            language=user_language,
            timezone=user_timezone,
            checks=planned_checks(validated_actions),
            suggestion=suggestion,
        ),
    )

    # ── 8. If no actions → return with suggestion only ───────────────
    if not acts:
        state_update[STATE_KEY_INITIATIVE_SKIPPED_REASON] = decision.reasoning
        return state_update

    # Emit one initiative_actions_executed_total per proposed action
    with suppress(Exception):
        from src.infrastructure.observability.metrics_initiative import (
            initiative_actions_executed_total,
        )

        for _action in decision.actions:
            initiative_actions_executed_total.labels(tool_name=_action.tool_name).inc()

    # ── 9. Every proposed check refused by the read-only validation ──
    if not validated_actions:
        logger.warning("initiative_all_actions_rejected", run_id=run_id)
        state_update[STATE_KEY_INITIATIVE_SKIPPED_REASON] = "all_actions_non_readonly"
        return state_update

    # ── 10. Build and execute plan ───────────────────────────────────
    from src.domains.agents.orchestration.mappers import (
        build_execution_result,
        map_execution_result_to_agent_result,
    )
    from src.domains.agents.orchestration.parallel_executor import execute_plan_parallel
    from src.domains.agents.semantic.param_guard import config_with_person_names
    from src.domains.agents.utils.state_cleanup import cleanup_dict_by_turn_id

    logger.info(
        "initiative_executing",
        action_count=len(validated_actions),
        tool_names=[a.tool_name for a in validated_actions],
        run_id=run_id,
    )
    plan = _build_initiative_plan(validated_actions, config)
    par_result = await execute_plan_parallel(
        execution_plan=plan,
        # Semantic guard: person names travel via configurable (see param_guard)
        config=config_with_person_names(config, state),
        run_id=f"initiative_{run_id}",
        initial_registry=state.get("registry"),
        turn_id=state.get(STATE_KEY_CURRENT_TURN_ID),
    )

    # ── 11. Convert ParallelExecutionResult → ExecutionResult for mapper ─
    # The same conversion as task_orchestrator_node, one implementation.
    execution_result = build_execution_result(plan.steps, par_result.completed_steps)

    turn_id = state.get(STATE_KEY_CURRENT_TURN_ID, 0)
    new_agent_results = map_execution_result_to_agent_result(
        execution_result=execution_result,
        plan_id=plan.plan_id,
        turn_id=turn_id,
        data_registry=par_result.registry,
    )

    # Rename composite keys to avoid collision with task_orchestrator results.
    # map_execution_result_to_agent_result uses "plan_executor" as agent name,
    # which would overwrite the original execution results.
    from src.domains.agents.orchestration.mappers import make_agent_result_key

    # Re-key under "initiative" to avoid collision with task_orchestrator's "plan_executor"
    initiative_key = make_agent_result_key(turn_id, NODE_INITIATIVE)
    renamed_results: dict[str, Any] = (
        {initiative_key: next(iter(new_agent_results.values()))} if new_agent_results else {}
    )

    state_update[STATE_KEY_AGENT_RESULTS] = cleanup_dict_by_turn_id(
        {**state.get(STATE_KEY_AGENT_RESULTS, {}), **renamed_results},
        max_results=settings.max_agent_results,
        label="agent_results",
    )

    # registry: merge_registry reducer handles merge
    state_update["registry"] = par_result.registry
    # current_turn_registry: NO reducer → explicit merge
    existing_ctr = state.get("current_turn_registry") or {}
    state_update["current_turn_registry"] = merge_registry_items(existing_ctr, par_result.registry)

    # ── 12. Store initiative results for debug panel ─────────────────
    initiative_results = list(state.get(STATE_KEY_INITIATIVE_RESULTS, []))
    initiative_results.append(
        {
            "iteration": iteration,
            "reasoning": decision.reasoning,
            "actions_executed": len(validated_actions),
            "actions": [a.model_dump() for a in validated_actions],
            "suggestion": suggestion,
            "registry_ids": list(par_result.registry.keys()),
        }
    )
    state_update[STATE_KEY_INITIATIVE_RESULTS] = initiative_results

    logger.info(
        "initiative_completed",
        actions_executed=len(validated_actions),
        registry_items=len(par_result.registry),
        has_suggestion=suggestion is not None,
        run_id=run_id,
    )
    return state_update

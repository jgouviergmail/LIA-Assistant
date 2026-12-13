"""
QueryIntelligence Helpers - Centralized utilities for QueryIntelligence access.

Architecture v3 - Intelligence, Autonomy, Relevance.

This module provides utilities for accessing QueryIntelligence from LangGraph state,
handling both object and dict formats transparently.

CONTEXT:
- LangGraph uses msgpack for checkpointing, which doesn't support custom classes
- Router node stores both: dict (for serialization) and object (for methods)
- Other nodes may receive either format depending on execution path
- These helpers provide a unified interface for both cases

Usage:
    from src.domains.agents.analysis.query_intelligence_helpers import (
        get_query_intelligence_from_state,
        get_qi_attr,
    )

    # Get full object (reconstructs from dict if needed)
    qi = get_query_intelligence_from_state(state)

    # Get single attribute (works with both formats)
    domains = get_qi_attr(state, "domains", default=[])
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from src.core.i18n import resolve_language
from src.domains.agents.analysis.efficacy_context import read_analysis, read_turn_context
from src.domains.agents.analysis.requested_outcomes import anchored_requirements, parse_requirements
from src.domains.agents.analysis.resolved_references import (
    ResolvedReferenceEntry,
    memory_subjects,
    read_resolved_references,
)
from src.domains.agents.constants import INTENTION_ACTION, STATE_KEY_ROUTING_HISTORY

if TYPE_CHECKING:
    from src.domains.agents.analysis.query_intelligence import QueryIntelligence

T = TypeVar("T")

# State keys
STATE_KEY_QUERY_INTELLIGENCE = "query_intelligence"
STATE_KEY_QUERY_INTELLIGENCE_OBJ = "_query_intelligence_obj"


def get_qi_attr[T](
    state: dict[str, Any],
    attr: str,
    default: T | None = None,
) -> T | None:
    """
    Get an attribute from QueryIntelligence in state (object or dict).

    This is the most efficient way to access a single attribute without
    reconstructing the full object.

    Args:
        state: LangGraph state dict
        attr: Attribute name (e.g., "domains", "english_query")
        default: Default value if attribute not found

    Returns:
        Attribute value or default

    Example:
        domains = get_qi_attr(state, "domains", default=[])
        english_query = get_qi_attr(state, "english_query", default="")
    """
    # Priority 1: Object version (has methods, faster attribute access)
    qi_obj = state.get(STATE_KEY_QUERY_INTELLIGENCE_OBJ)
    if qi_obj is not None:
        return getattr(qi_obj, attr, default)

    # Priority 2: Dict version (serialized)
    qi_dict = state.get(STATE_KEY_QUERY_INTELLIGENCE)
    if qi_dict is not None and isinstance(qi_dict, dict):
        return qi_dict.get(attr, default)  # type: ignore[no-any-return]

    return default


def get_query_intelligence_from_state(
    state: dict[str, Any],
) -> QueryIntelligence | None:
    """
    Get QueryIntelligence object from state, reconstructing if needed.

    Use this when you need the full object with its methods (e.g., to_serializable_dict).
    For simple attribute access, prefer get_qi_attr() which is more efficient.

    When reconstructing from dict, also restores ``resolved_context`` from its
    separate state key (``STATE_KEY_RESOLVED_CONTEXT``) since it cannot be
    serialized within the QueryIntelligence dict itself.

    Args:
        state: LangGraph state dict

    Returns:
        QueryIntelligence object or None if not available

    Example:
        qi = get_query_intelligence_from_state(state)
        if qi:
            snapshot = qi.to_serializable_dict()
    """
    # Priority 1: Object version
    qi_obj = state.get(STATE_KEY_QUERY_INTELLIGENCE_OBJ)
    if qi_obj is not None:
        return qi_obj  # type: ignore[no-any-return]

    # Priority 2: Reconstruct from dict
    qi_dict = state.get(STATE_KEY_QUERY_INTELLIGENCE)
    if qi_dict is not None and isinstance(qi_dict, dict):
        intelligence = reconstruct_query_intelligence(qi_dict)

        # FIX: Restore resolved_context from its separate state key.
        # resolved_context is a complex object (ResolvedContext) that cannot be
        # serialized within the QueryIntelligence dict. The router_node stores it
        # separately under STATE_KEY_RESOLVED_CONTEXT as a dict.
        # Without this, intelligence.resolved_context is always None after
        # reconstruction, causing the planner to miss pre-resolved entity IDs
        # (event_id, message_id, etc.) for REFERENCE_ACTION turns.
        # QueryIntelligence is frozen, so we use dataclasses.replace().
        if intelligence.resolved_context is None:
            from dataclasses import replace

            from src.domains.agents.constants import STATE_KEY_RESOLVED_CONTEXT
            from src.domains.agents.services.reference_resolver import ResolvedContext

            rc_dict = state.get(STATE_KEY_RESOLVED_CONTEXT)
            if rc_dict and isinstance(rc_dict, dict) and rc_dict.get("items"):
                intelligence = replace(
                    intelligence, resolved_context=ResolvedContext.from_dict(rc_dict)
                )

        return intelligence

    return None


def reconstruct_query_intelligence(data: dict[str, Any]) -> QueryIntelligence:
    """
    Reconstruct QueryIntelligence object from serialized dict.

    This is needed because LangGraph checkpointing serializes to msgpack,
    which doesn't support custom classes. The router node stores both
    the dict (for checkpointing) and the object (for in-memory access).

    Args:
        data: Dict from QueryIntelligence.to_serializable_dict()

    Returns:
        QueryIntelligence object

    Raises:
        ValueError: If data is None or not a dict
    """
    if data is None or not isinstance(data, dict):
        raise ValueError(f"Cannot reconstruct QueryIntelligence from {type(data)}")

    from src.domains.agents.analysis.query_intelligence import (
        QueryIntelligence,
        UserGoal,
    )

    # Reconstruct UserGoal enum from string
    user_goal_str = data.get("user_goal", "find_info")
    try:
        user_goal = UserGoal(user_goal_str)
    except ValueError:
        user_goal = UserGoal.FIND_INFORMATION

    return QueryIntelligence(
        original_query=data.get("original_query", ""),
        english_query=data.get("english_query", ""),
        english_enriched_query=data.get("english_enriched_query"),
        immediate_intent=data.get("immediate_intent", "search"),
        immediate_confidence=data.get("immediate_confidence", 0.5),
        user_goal=user_goal,
        goal_reasoning=data.get("goal_reasoning", ""),
        implicit_intents=data.get("implicit_intents", []),
        domains=data.get("domains", []),
        primary_domain=data.get("primary_domain", "general"),
        domain_scores=data.get("domain_scores", {}),
        domain_calibrated_scores=data.get("domain_calibrated_scores", {}),
        turn_type=data.get("turn_type", "ACTION"),
        resolved_context=None,  # Complex object, can't reconstruct
        source_turn_id=data.get("source_turn_id"),
        source_domain=data.get("source_domain"),
        resolved_references=read_resolved_references(data.get("resolved_references")),
        anticipated_needs=data.get("anticipated_needs", []),
        fallback_strategies=data.get("fallback_strategies", []),
        suggested_enrichments=data.get("suggested_enrichments", []),
        route_to=data.get("route_to", "planner"),
        bypass_llm=data.get("bypass_llm", False),
        confidence=data.get("confidence", 0.5),
        user_language=resolve_language(data.get("user_language")),
        reasoning_trace=data.get("reasoning_trace", []),
        intelligent_mechanisms=data.get("intelligent_mechanisms", {}),
        # Validation hints (v3.1) - CRITICAL for semantic validation
        is_mutation_intent=data.get("is_mutation_intent", False),
        has_cardinality_risk=data.get("has_cardinality_risk", False),
        # FOR_EACH pattern detection (v3.1) - CRITICAL for debug panel
        constraint_hints=data.get("constraint_hints", {}),
        for_each_detected=data.get("for_each_detected", False),
        for_each_collection_key=data.get("for_each_collection_key"),
        cardinality_magnitude=data.get("cardinality_magnitude"),
        cardinality_mode=data.get("cardinality_mode", "single"),
        # Knowledge Enrichment (Brave Search) - CRITICAL for debug panel
        encyclopedia_keywords=data.get("encyclopedia_keywords", []),
        is_news_query=data.get("is_news_query", False),
        # App self-knowledge
        is_app_help_query=data.get("is_app_help_query", False),
        # Skill activation - CRITICAL for SkillBypassStrategy and response_node
        detected_skill_name=data.get("detected_skill_name"),
        # Indexable vs Semantic hint - CRITICAL for semantic_validator leak detection
        semantic_filter_terms=tuple(data.get("semantic_filter_terms", ())),
        has_temporal_reference=bool(data.get("has_temporal_reference", False)),
        efficacy_analysis=read_analysis(data.get("efficacy_analysis")),
        efficacy_context=read_turn_context(data.get("efficacy_context")),
        requested_outcomes=anchored_requirements(
            parse_requirements(data.get("requested_outcomes")),
            data.get("original_query", ""),
            data.get("domains", []),
            trusted_checkpoint=True,
        ),
    )


def resolve_actionable_domain(state: dict[str, Any]) -> str | None:
    """The turn's primary domain, when the ROUTER classified it actionable.

    The single declaration of "an actionable domain turn" for every consumer
    that must recognise one (the recurrence ledger write and the initiative
    suggestion). Two wordings of it always diverge (ADR-255) — and one of them
    silently did: both callers used to read ``get_qi_attr(state, "intent")``,
    an attribute ``QueryIntelligence`` has never declared, so the read
    returned ``None`` for every turn and the ledger recorded nothing against
    227 actionable turns in production (measured 2026-09-11).

    The intention comes from ``routing_history`` — the router's own decision,
    in the closed vocabulary ``action`` | ``conversation`` | ``unknown``, and
    the SAME value ``product_outcomes.result_type`` is derived from, so a turn
    the dashboard counts as an action is a turn the ledger records. Entries are
    read tolerantly: LangGraph checkpoints round-trip through msgpack, so the
    last route may arrive as an object or as a dict.

    The recurrence SIGNATURE is the primary domain alone: production has only
    ever stored single-domain keys, and composing the secondary domains would
    fragment every stored key (fewer days per signature, needs further out of
    reach) — a separate decision, to be measured before it is taken. And it is
    a REGISTERED domain, on the rule the product-outcomes capture already
    applies: the value becomes a Redis key tail and the domain a habit proposal
    names (ADR-375), so a stray spelling is not a domain (2026-09-11).

    Args:
        state: LangGraph state dict.

    Returns:
        The primary domain when the router routed this turn as an action and
        a domain was resolved; None otherwise.
    """
    history = state.get(STATE_KEY_ROUTING_HISTORY) or []
    if not history:
        return None
    last_route = history[-1]
    intention = (
        last_route.get("intention")
        if isinstance(last_route, dict)
        else getattr(last_route, "intention", None)
    )
    if intention != INTENTION_ACTION:
        return None
    from src.domains.agents.registry.domain_bounds import is_registered_domain

    primary = get_qi_attr(state, "primary_domain", default=None)
    return str(primary) if is_registered_domain(primary) else None


def turn_references(state: Mapping[str, Any]) -> tuple[ResolvedReferenceEntry, ...]:
    """The CURRENT turn's resolved references — the one reader of their checkpointed form.

    Read from the turn's serialized QueryIntelligence, which the router rewrites
    on every turn and the checkpoint carries through a HITL interrupt. Never from
    a state copy of its own: written only when non-empty, such a copy was
    inherited by every later turn (ADR-120 amendment 2026-10-11).

    Args:
        state: The graph state.

    Returns:
        The references, possibly empty.
    """
    intelligence = state.get(STATE_KEY_QUERY_INTELLIGENCE)
    if not isinstance(intelligence, Mapping):
        return ()
    return read_resolved_references(intelligence.get("resolved_references"))


def turn_memory_subjects(state: Mapping[str, Any]) -> tuple[str, ...]:
    """Who the CURRENT turn designates, as lookups into the person's memories.

    Read after the router only: before it, the state still holds the previous
    turn's QueryIntelligence.

    Args:
        state: The graph state.

    Returns:
        The subjects (``memory_subjects``), possibly empty.
    """
    return memory_subjects(turn_references(state))


__all__ = [
    "resolve_actionable_domain",
    "get_qi_attr",
    "get_query_intelligence_from_state",
    "reconstruct_query_intelligence",
    "STATE_KEY_QUERY_INTELLIGENCE",
    "STATE_KEY_QUERY_INTELLIGENCE_OBJ",
    "turn_memory_subjects",
    "turn_references",
]

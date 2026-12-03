"""
Agents domain models.
Defines LangGraph state with message truncation reducer compatible with PostgresCheckpointer.
"""

import math
import uuid
from typing import Annotated, Any, cast

import tiktoken
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.messages.utils import trim_messages
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

from src.core.config import settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE, REDUCER_TOKEN_COUNT_CACHE_MAX_SIZE
from src.core.field_names import (
    FIELD_METADATA,
    FIELD_RUN_ID,
    FIELD_SESSION_ID,
    FIELD_USER_ID,
)
from src.core.i18n import resolve_language
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.data_registry.state import merge_registry
from src.domains.agents.utils.message_filters import remove_orphan_tool_messages
from src.domains.agents.utils.react_budget import react_turn_reset
from src.domains.agents.utils.react_execution_contracts import CachedRead, ReadObservation
from src.infrastructure.llm.message_view import stored_model_view
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

# Per-message token-count memoization for the truncation reducer.
# The reducer runs on EVERY update of the messages channel and used to
# re-encode the ENTIRE history through tiktoken each time — synchronous CPU
# on the event loop, repeated several times per turn (noticeable on long
# histories with large ToolMessages). Message content is immutable once in
# history (HITL replacement goes through RemoveMessage + a NEW message id),
# so counts are cached by message id, guarded by the model-content fingerprint.
# dict[message_id] -> ((content_length, content_hash), token_count)
_token_count_cache: dict[str, tuple[tuple[int, int], int]] = {}


def _count_message_tokens(message: BaseMessage, encoding: tiktoken.Encoding) -> int:
    """Count tokens for one message with per-message-id memoization.

    Args:
        message: Message whose string content is counted (non-str content
            counts as 0, matching the previous behavior).
        encoding: tiktoken encoding to use on cache miss.

    Returns:
        Token count for the message content.
    """
    view = stored_model_view(message)
    content = view if view is not None else message.content
    if not isinstance(content, str):
        return 0

    msg_id = message.id
    fingerprint = (len(content), hash(content))
    if msg_id is not None:
        cached = _token_count_cache.get(msg_id)
        if cached is not None and cached[0] == fingerprint:
            return cached[1]

    token_count = len(encoding.encode(content))

    if msg_id is not None:
        # Bounded FIFO eviction (insertion order)
        while len(_token_count_cache) >= REDUCER_TOKEN_COUNT_CACHE_MAX_SIZE:
            oldest_key = next(iter(_token_count_cache))
            del _token_count_cache[oldest_key]
        _token_count_cache[msg_id] = (fingerprint, token_count)

    return token_count


def add_messages_with_truncate(
    left: list[BaseMessage], right: list[BaseMessage]
) -> list[BaseMessage]:
    """
    Reducer function for messages that truncates history by tokens first, then by message count.
    Wraps LangGraph's add_messages to support RemoveMessage, then applies truncation.

    Strategy:
    1. Use add_messages(left, right) to handle RemoveMessage properly (LangGraph v1.0 best practice)
    2. Truncate by tokens (MAX_TOKENS_HISTORY) using tiktoken o200k_base encoding
    3. Fallback: If still too many messages, limit by count (MAX_MESSAGES_HISTORY)
    4. Always preserve SystemMessage at the start
    5. Validate OpenAI message sequence (remove orphan ToolMessages)

    The add_messages wrapper ensures that RemoveMessage(id=...) operations are properly
    handled before truncation, allowing for message replacement in HITL workflows.

    The validation step ensures that truncation doesn't create invalid message sequences
    where a ToolMessage exists without its corresponding AIMessage with tool_calls.
    This prevents OpenAI API errors like:
    "messages with role 'tool' must be a response to a preceeding message with 'tool_calls'"

    Args:
        left: Existing messages in state.
        right: New messages to add (may include RemoveMessage instances).

    Returns:
        Truncated and validated list of messages.

    Note:
        Compatible with PostgresCheckpointer for future state persistence.
        Orphan ToolMessages are logged with WARNING level for observability.
        RemoveMessage support added for LangGraph v1.0 compatibility.
    """
    # NOTE (Lot A, 2026-09): both truncation branches below are followed by
    # ``_ensure_turn_anchor`` — a single ReAct turn can outgrow the window on
    # its own (2 messages per iteration; the count cap evicts the turn's
    # HumanMessage at ceil(max_messages_history / 2) iterations, measured at
    # exactly 75 with the default 150) and the windowing downstream splits the
    # current turn at the LAST HumanMessage. Without the anchor the model
    # finishes the turn with no stated goal.

    # Step 0: Use add_messages to properly handle RemoveMessage instances
    # This is the LangGraph v1.0 best practice for message management
    # Ignore type error: add_messages has a very broad input signature
    all_messages_result = add_messages(left, right)  # type: ignore
    # add_messages returns a list, but mypy sees the broad union type
    all_messages = cast(list[BaseMessage], all_messages_result)

    if not all_messages:
        return []

    # Step 1: Truncate by TOKENS first (preserves recent context better)
    try:
        encoding = tiktoken.get_encoding(settings.token_encoding_name)

        def token_counter(messages: list[BaseMessage]) -> int:
            """Count tokens in messages using tiktoken (memoized per message)."""
            return sum(_count_message_tokens(m, encoding) for m in messages)

        trimmed_result = trim_messages(
            all_messages,
            max_tokens=settings.max_tokens_history,
            strategy="last",  # Keep most recent messages
            token_counter=token_counter,
            include_system=True,  # Always preserve SystemMessage
        )
        # trim_messages returns list[BaseMessage]
        trimmed = trimmed_result

        logger.debug(
            "messages_truncated_by_tokens",
            original_count=len(all_messages),
            truncated_count=len(trimmed),
            max_tokens=settings.max_tokens_history,
        )

    except Exception as e:
        logger.warning(
            "token_truncation_failed_fallback_to_messages",
            error=str(e),
            fallback_max_messages=settings.max_messages_history,
        )
        # Fallback to simple message count limit
        trimmed = all_messages

    # Step 2: Fallback - Limit by MESSAGE COUNT if still too many
    if len(trimmed) > settings.max_messages_history:
        # Keep system messages + recent N messages
        system_msgs = [m for m in trimmed if isinstance(m, SystemMessage)]
        recent_msgs = trimmed[-settings.max_messages_history :]

        # Merge, avoiding duplicates
        final = system_msgs + [m for m in recent_msgs if m not in system_msgs]

        logger.debug(
            "messages_truncated_by_count",
            original_count=len(trimmed),
            final_count=len(final),
            max_messages=settings.max_messages_history,
        )

        # Step 3: Validate OpenAI message sequence (remove orphan ToolMessages)
        validated = remove_orphan_tool_messages(_ensure_turn_anchor(all_messages, final))
        return validated

    # Step 3: Validate OpenAI message sequence (remove orphan ToolMessages)
    validated = remove_orphan_tool_messages(_ensure_turn_anchor(all_messages, list(trimmed)))
    return validated


def count_messages_tokens_cached(messages: list[BaseMessage]) -> int:
    """Count tokens across messages through the reducer's per-message cache.

    Public seam over ``_count_message_tokens`` so hot paths (the ReAct
    delivered-context metric, Lot D) reuse the SAME memoization the truncation
    reducer already maintains — an unchanged ToolMessage is never re-encoded.
    Non-string content counts as 0, matching the reducer's behaviour.

    Args:
        messages: Messages to count.

    Returns:
        Total token count for the string contents.
    """
    if not messages:
        return 0
    encoding = tiktoken.get_encoding(settings.token_encoding_name)
    return sum(_count_message_tokens(message, encoding) for message in messages)


def _ensure_turn_anchor(
    all_messages: list[BaseMessage], kept: list[BaseMessage]
) -> list[BaseMessage]:
    """Re-pin the turn's last ``HumanMessage`` when truncation evicted it.

    The anchor is the LAST HumanMessage of the full (pre-truncation) list —
    the question the current turn is answering. In a normal conversation it
    always sits inside the kept tail, so this function returns ``kept``
    unchanged; it only acts when a single turn produced enough messages to
    push its own question out of the window (long ReAct loops).

    Placement: right after the leading SystemMessages (compaction summary
    included), i.e. before every kept loop message — chronologically correct,
    since the anchor predates all of them.

    Args:
        all_messages: Full message list after ``add_messages``, before any trim.
        kept: The messages the truncation decided to keep.

    Returns:
        ``kept`` unchanged, or a copy with the anchor re-inserted.
    """
    anchor: HumanMessage | None = None
    for message in reversed(all_messages):
        if isinstance(message, HumanMessage):
            anchor = message
            break
    if anchor is None:
        return kept

    anchor_id = anchor.id
    for message in kept:
        if message is anchor or (anchor_id is not None and message.id == anchor_id):
            return kept

    insert_at = 0
    while insert_at < len(kept) and isinstance(kept[insert_at], SystemMessage):
        insert_at += 1

    # WARNING on purpose: firing means a SINGLE turn outgrew the state window.
    # ``budget_coupling_exposed`` names the expected cause (the iteration
    # budget can reach the eviction point of the count cap); False here while
    # the warning fires points at another cause — oversized payloads tripping
    # the TOKEN trim. Early tool results of the turn were evicted; the
    # question is preserved. Counts and ids only, no content.
    logger.warning(
        "turn_anchor_repinned",
        total_messages=len(all_messages),
        kept_messages=len(kept),
        anchor_id=anchor_id,
        budget_coupling_exposed=react_budget_exceeds_state_window(
            settings.react_agent_max_iterations, settings.max_messages_history
        ),
    )
    return [*kept[:insert_at], anchor, *kept[insert_at:]]


def react_budget_exceeds_state_window(max_iterations: int, max_messages_history: int) -> bool:
    """True when a single ReAct turn can outgrow the state's message window.

    Each ReAct iteration appends 2 messages (AIMessage + ToolMessage); the
    turn's HumanMessage is evicted by the count cap at iteration
    ``ceil(max_messages_history / 2)`` — verified empirically at exactly 75
    for the default 150. ``_ensure_turn_anchor`` makes the eviction harmless
    for the QUESTION, but the turn's earliest tool results are still dropped;
    this predicate names the coupling between the two settings so tests and
    documentation state it once.

    Args:
        max_iterations: ``settings.react_agent_max_iterations``.
        max_messages_history: ``settings.max_messages_history``.

    Returns:
        True when the configured budget can reach the eviction point.
    """
    return max_iterations >= math.ceil(max_messages_history / 2)


class MessagesState(TypedDict):
    """
    LangGraph state for conversational agents.
    Compatible with future PostgresCheckpointer for state persistence.

    Schema Version: 1.0 (introduced 2025-10-27)
    Migration Path:
        - v1.0: Initial schema with turn-based isolation
        - Future v2.0: May add parallel execution support, streaming state, etc.

    Attributes:
        messages: List of conversation messages with automatic truncation reducer.
        metadata: Additional metadata (run_id, user_id, session_id, etc.).
        routing_history: History of router decisions for analysis/debugging.
        agent_results: Results from executed agents, the most recent complete turns
                      kept under ``max_agent_results`` by every writer (pipeline and ReAct).
                      Keys format: "turn_id:agent_name" (e.g., "3:contacts_agent").
        orchestration_plan: Current execution plan from TaskOrchestrator (V1: sequential).
        current_turn_id: Counter tracking conversation turns (incremented on each user message).
        user_timezone: User's IANA timezone for temporal context in prompts (e.g., "Europe/Paris").
        user_language: User's language code for localized responses (e.g., "fr", "en").
        oauth_scopes: OAuth scopes from active connectors (e.g., ["https://www.googleapis.com/auth/contacts.readonly"]).
        _schema_version: Schema version for forward/backward compatibility (LangGraph v1.0 best practice).

    Schema Evolution Notes:
        - Always increment _schema_version when adding/removing/renaming fields
        - Write migration functions in models.py for backward compatibility
        - Test migrations with checkpoint recovery scenarios
    """

    messages: Annotated[list[BaseMessage], add_messages_with_truncate]
    metadata: dict[str, Any]
    routing_history: list[Any]  # Will be RouterOutput objects
    agent_results: dict[str, Any]  # AgentResult objects, bounded by max_agent_results
    orchestration_plan: Any | None  # OrchestratorPlan object
    execution_plan: Any | None  # ExecutionPlan from planner (Phase 5)
    planner_metadata: dict[str, Any] | None  # Planner metadata for streaming to frontend (Phase 5)
    planner_error: (
        dict[str, Any] | None
    )  # Planner error/warning for streaming to frontend (Phase 5)
    current_turn_id: int  # Conversation turn counter for agent result isolation
    session_id: (
        str  # Session identifier for context isolation (Phase 5 - matches thread_id from config)
    )
    user_timezone: str  # User's IANA timezone (e.g., "Europe/Paris", "America/New_York")
    user_language: str  # User's language code (e.g., "fr", "en", "es", "de", "it")
    user_display_name: (
        str | None
    )  # User's friendly first name (full_name → email local part) for sender/signature context
    personality_instruction: (
        str | None
    )  # LLM personality prompt instruction (from Personality.prompt_instruction)
    oauth_scopes: list[
        str
    ]  # OAuth scopes from active connectors (e.g., ["https://www.googleapis.com/auth/contacts.readonly"])
    _schema_version: str  # Schema version (e.g., "1.0", "1.1", "2.0")

    # Phase 5.2B-asyncio: Parallel execution support (native Python asyncio)
    # completed_steps populated by parallel_executor after asyncio.gather() completes
    completed_steps: dict[str, dict[str, Any]]  # Step results by step_id

    # Phase 8: Plan-level HITL approval support
    validation_result: Any | None  # ValidationResult from planner (contains requires_hitl flag)
    plan_approved: bool | None  # True = approved, False = refused, None = no verdict (ADR-263)
    plan_rejection_reason: str | None  # Rejection reason if plan_approved = False

    # Phase 2 OPTIMPLAN: Semantic Validation (Issue #60)
    semantic_validation: Any | None  # SemanticValidationResult from semantic_validator_node
    clarification_response: str | None  # User response to clarification question
    clarification_field: str | None  # Field for which clarification was asked (e.g., "subject")
    needs_replan: bool  # Flag to trigger planner regeneration after clarification
    replan_instructions: str | None  # Instructions for planner when replanning (from approval_gate)
    exclude_sub_agent_tools: bool  # F6: Exclude sub-agent tools from catalogue during replan
    planner_iteration: (
        int  # Counter for clarification iterations (max: PLANNER_MAX_REPLANS setting)
    )

    # Phase 5.5: Post-processing streaming support
    # When response_node performs post-processing (e.g., photo HTML injection) after LLM generation,
    # it signals via this field so streaming service can emit a STREAM_REPLACE chunk.
    # This ensures frontend receives the complete post-processed content including photos/media.
    content_final_replacement: str | None  # Full post-processed content to replace streamed tokens

    # Context resolution: Turn-based context management for follow-up questions
    # These fields enable proper context handling when users reference previous results
    # (e.g., "and the second one?", "this one", "give me their contact details")
    last_action_turn_id: int | None  # Last turn that executed agents (for reference resolution)
    turn_type: str | None  # Turn classification: "action" | "reference" | "conversational"
    resolved_context: dict[str, Any] | None  # Resolved context items from reference resolution
    detected_intent: (
        str | None
    )  # Semantic intent from SemanticIntentDetector (action|detail|search|list|full)

    # Data Registry (LIA Adaptive Rendering System): Registry for rich frontend rendering
    # The registry stores complete data items (contacts, emails, events) that are:
    # 1. Sent to frontend via SSE (registry_update event)
    # 2. Referenced by LLM using DSL tags (<View id="..." />, <Ref id="...">)
    # 3. Rendered as rich React components by frontend
    # Registry is merged using the merge_registry reducer (last write wins for same ID)
    registry: Annotated[dict[str, RegistryItem], merge_registry]

    # Current Turn Registry (for streaming/display only)
    # This field stores ONLY items touched in the current turn, WITHOUT merging.
    # Used by streaming_service to emit registry_update with correct items.
    # BugFix 2025-12-31: "detail of the second" was showing 2 contacts instead of 1
    # because registry (with merge_registry reducer) accumulated all items.
    # This field is overwritten each turn (no reducer = simple overwrite semantics).
    current_turn_registry: dict[str, RegistryItem] | None
    # What the answers SHOWED, per turn — the registry ids each answer presented, in
    # the order the person saw them (``context/shown_items.py``, ADR-367 amendment):
    # the one record an ordinal and a description are read on.
    shown_items: list[dict[str, Any]]
    # « Which one? » before a plan acts on one of several items a lookup found
    # (``nodes/plan_choice.py``): the lookups already run, the question pending,
    # the answers — keyed by plan and turn, so a stale one never matches.
    plan_choice: dict[str, Any] | None

    # Data Registry LOT 4.3: Draft/Critique HITL support
    # When a registry-enabled tool creates a draft requiring confirmation (requires_confirmation=True),
    # parallel_executor populates pending_draft_critique for draft_critique_node to handle.
    # After user confirms/edits/cancels, draft_action_result contains the decision.
    pending_draft_critique: dict[str, Any] | None  # PendingDraftInfo from parallel_executor
    pending_drafts_queue: list[dict[str, Any]]  # The drafts still to be reviewed after this one
    # ADR-288: True only for a pre-approved FOR_EACH lot (shown whole, confirmed
    # whole); any other queue is walked ONE draft per interrupt, the decisions
    # banked in confirmed_drafts and executed together after the last one.
    pending_drafts_grouped: bool
    confirmed_drafts: list[dict[str, Any]]
    draft_action_result: dict[str, Any] | None  # User decision: confirm/edit/cancel with details
    # Spec 2026-10-29 D7: the plan's steps that wait for the person's answer
    # (``nodes/plan_resume.py``) — {plan_id, held, pending, resumed, not_run}
    held_plan: dict[str, Any] | None
    # The decisions the resume executed, keyed by draft id (``batch:`` and every
    # id for a batch), as ``to_agent_result()`` dicts: the response states them
    # and executes nothing again.
    executed_drafts: dict[str, dict[str, Any]]
    # Draft EDIT loop state (replay-safe self-loop): one interrupt per node
    # execution — the modified draft is returned as a state update and
    # checkpointed BEFORE the next interrupt, so a resume never re-runs past
    # LLM modifications (previously the in-node while-loop replayed every
    # modifier.modify() call on each resume).
    draft_edit_iteration: int  # Edit/replan/clarify passes for the pending draft
    draft_clarification_question: str | None  # Surfaced on the next critique payload
    # FOR_EACH bulk-cancel flags. NOTE: these keys were written by the
    # historical in-orchestrator cancel path but were NEVER declared here —
    # LangGraph silently dropped them (latent bug; only draft_action_result
    # carried the cancellation). Declared as part of the 2026-07 replay-safe
    # FOR_EACH work so the response node can actually read them.
    for_each_cancelled: bool
    cancellation_reason: str | None
    # FOR_EACH HITL context (replay-safe, 2026-07): pre-executed provider data
    # + edit-loop state, written by task_orchestrator BEFORE any interrupt and
    # consumed by the dedicated for_each_confirm node. Keys: plan_id, turn_id,
    # steps, pre_executed_steps, pre_exec_registry, item_previews,
    # total_affected, filtered_indices, iteration, approved.
    for_each_hitl_ctx: dict[str, Any] | None

    # ==========================================================================
    # HITL Dispatch: Generic Human-in-the-Loop Support
    # ==========================================================================
    # These fields support HITL interaction types beyond draft_critique:
    # - Tool Confirmation: When tools without drafts need user approval
    # Which of several shown items the person meant is asked before planning
    # (reference_disambiguation_node, ADR-367), from resolved_context's candidates.

    # Tool Confirmation (tools without drafts): Explicit user approval for sensitive operations
    pending_tool_confirmation: dict[str, Any] | None  # ToolConfirmationContext from tool executor
    tool_confirmation_result: dict[str, Any] | None  # User decision: confirm/cancel

    # ==========================================================================
    # LLM-Native Semantic Architecture State Keys
    # ==========================================================================
    # These fields enable the new semantic architecture that replaces keyword-based routing
    # with LLM function calling + embeddings for tool selection.
    #
    # Context Loader (Phase 0): Query enrichment and temporal/coreference resolution
    working_query: str | None  # Enriched query after context resolution
    working_query_english: (
        str | None
    )  # Semantic Pivot: English intent for tool matching (critical for embeddings)
    context_resolutions: list[dict[str, Any]]  # List of resolutions applied (temporal, coreference)
    context_confidence: float  # Confidence score of resolution (0.0-1.0)

    # Semantic Agent (Phase 2): ReAct loop with function calling
    filtered_tools: list[str]  # Tool names selected by semantic matching
    react_iteration: int  # ReAct loop iteration counter (protection against infinite loops)
    # ADR-238: per-turn adaptive iteration budget (None = fixed historical cap).
    react_max_iterations_effective: int | None
    react_productive_iterations: int  # ADR-248: iterations that brought results back
    react_scripts: list[dict[str, Any]]  # ADR-249: ephemeral scripts, admin debug only
    # ADR-327: the skills the loop ACTIVATED this turn (the tool's own answer
    # names them). The response node reads it so it never runs the skill
    # runner for a skill the loop already ran — in ReAct the loop is the
    # runner. Reset per turn with the other accumulators.
    react_activated_skills: list[str]
    react_script_runs: int  # ADR-249: script runs consumed this turn (budget)
    pending_tool_calls: list[dict[str, Any]]  # Tool calls awaiting HITL approval/execution

    # HITL Tool Gate (Phase 3): Tool-level approval for sensitive operations
    approved_tool_calls: list[dict[str, Any]]  # Tools approved for execution
    tool_approval_required: bool  # Whether HITL approval was needed for this turn

    # Tool Executor (Phase 4): Tool execution results for response synthesis
    # These fields are populated by tool_executor_node and read by response_node
    tool_results: list[dict[str, Any]]  # Results from executed tools (tool_id, tool_name, result)
    execution_errors: list[
        dict[str, Any]
    ]  # Errors from failed tool executions (tool_id, tool_name, error)

    # ==========================================================================
    # V3 Architecture: Query Intelligence State
    # ==========================================================================
    # QueryIntelligence from router_node_v3 for planner_node_v3 consumption.
    # Contains: intent, domains, turn_type, resolved_context, etc.
    query_intelligence: Any | None  # QueryIntelligence from QueryAnalyzerService

    # Tool Selection Result from router_node_v3 for debug panel.
    # Contains: selected_tools, top_score, has_uncertainty, all_scores (calibrated).
    # Serialized as dict for LangGraph streaming compatibility.
    tool_selection_result: dict[str, Any] | None  # ToolSelectionResult serialized

    # PlanningResult from planner_node_v3 for debug panel streaming.
    # Contains: filtered_catalogue, used_template, used_panic_mode, tokens_used, etc.
    # Needed to extract filtered_catalogue for tool_selection debug metrics.
    planning_result: Any | None  # PlanningResult from SmartPlannerService

    # Knowledge Enrichment (Brave Search): Results for debug panel
    # Stores enrichment execution result from response_node for debug metrics emission.
    # Contains: endpoint, keyword_used, results_count, from_cache, error, skip_reason
    knowledge_enrichment_result: dict[str, Any] | None

    # Memory Injection: Debug details for debug panel
    # Stores injected memory details from response_node for tuning min_score/max_results.
    # Contains: memories list (content, score, category), emotional_state, settings used
    memory_injection_debug: dict[str, Any] | None

    # RAG Spaces: Stores injected RAG chunk details from response_node for debug panel.
    # Contains: spaces_searched, chunks_found, chunks_injected, chunks list
    rag_injection_debug: dict[str, Any] | None

    # Personal Journals: Stores injected journal entry details from response_node for debug panel.
    # Contains: entries_found, entries_injected, total_chars_injected, entries list
    journal_injection_debug: dict[str, Any] | None

    # Personal Journals (Planner): Stores injected journal entry details from planner_node for debug.
    # Contains: entries_found, entries_injected, total_chars_injected, entries list
    journal_planner_injection_debug: dict[str, Any] | None

    # Personal Journals — deferred self-evaluation (T → T+1, ADR-079).
    # Lists the entry UUIDs that were actually injected at the previous turn so
    # that the next turn's extraction can observe the user's reaction and signal
    # `evidence_outcome = evidence|contradiction` on the relevant entries.
    # Reset gracefully on conversation reset (no IDs available → extraction skips
    # the deferred-eval section silently).
    injected_journal_ids: list[str] | None
    injected_journal_revisions: dict[str, int] | None

    # Context Compaction: Intelligent history summarization (F4)
    # When conversation history exceeds a dynamic token threshold, the compaction node
    # summarizes old messages preserving critical identifiers (UUIDs, URLs, IDs).
    compaction_summary: str | None  # Last compaction summary (for debug/audit)
    compaction_count: int  # Number of compactions performed in this session
    # Debug panel: strategy/tokens_saved/messages_removed of the LAST compaction
    compaction_debug: dict[str, Any] | None

    # Initiative Phase: Post-execution proactive enrichment (ADR-062)
    # The initiative node evaluates execution results and may execute read-only
    # complementary actions or suggest write actions to the user.
    initiative_iteration: int  # Iteration counter (0 = not evaluated yet)
    initiative_results: list[dict[str, Any]]  # Actions executed + reasoning per iteration
    initiative_skipped_reason: str | None  # Why initiative was skipped (debug panel)
    initiative_suggestion: str | None  # Proactive write suggestion for response_node
    initiative_followups: list[str] | None  # Tappable follow-up chips (UXR A2)

    # ReAct Execution Mode (ADR-070)
    execution_mode: str | None  # "pipeline" | "react" (from user preference)
    # ADR-311: "frequent" | "occasional" — what the ReAct loop shapes its prompt for,
    # published by the router at the turn's start and read by the loop's nodes.
    exchange_rhythm: str | None
    react_agent_result: dict[str, Any] | None  # Final metadata (iteration_count, mode)
    # react_iteration: reuses existing field from line 304 (Semantic Agent Phase 2)
    react_tool_names: list[str]  # Tool names selected for this ReAct session
    react_hitl_map: dict[str, bool]  # tool_name → hitl_required
    # Wall clock of the turn's setup: the HITL-wait metric, and the moment every call
    # of the turn reads its history's annotations (ADR-351, react_history).
    react_start_time: float | None
    # ADR-169: the turn's system blocks live here, NOT in `messages`. Appending
    # them to the message list persisted one copy per turn, which the windowing
    # then hoisted to the front of every payload.
    react_system_blocks: list[str]
    # ADR-170: cumulative COMPUTE time of the ReAct loop. The wall clock cannot
    # be used: an interrupted node never returns, so a HITL approval that takes
    # longer than the timeout would end the turn on the very next routing.
    react_elapsed_seconds: float
    # ADR-256: cumulative time spent INSIDE tools this turn. Separate from the
    # reasoning seconds above: a delegating tool opens its own LLM loop, and
    # summing the two would let one delegation exhaust the reasoning budget.
    react_tool_seconds: float
    # ADR-170: HMAC digest → count of identical tool requests within the turn.
    # Only the digest is stored: never the tool name, never the arguments.
    react_call_digests: dict[str, int]
    react_read_results: dict[str, CachedRead]
    react_read_observations: dict[str, ReadObservation]
    react_last_productive_message_id: str | None
    requested_outcome_evidence: list[dict[str, object]]
    semantic_value_bindings: list[dict[str, object]]
    semantic_source_observations: dict[str, dict[str, object]]
    semantic_source_valid_after: str | None
    # Execution provenance accumulates with tool results, survives HITL, and
    # resets centrally at turn start; it is never part of displayed registry cards.
    semantic_source_revision: str | None
    semantic_registry_proofs: dict[str, dict[str, object]]
    # ADR-310: the recovery passes of this turn, one record per pass — the id of
    # the draft's predecessor, the draft (removed from the thread) and its gaps.
    react_recovery_passes: list[dict[str, Any]]
    # ADR-275 (amended): the provider cut the loop's last model output at its
    # budget. The cut message is never written to `messages`; this flag is what
    # ends the loop and tells the finalize node why.
    react_output_truncated: bool
    # ADR-385: the person's notes the loop read this turn, one record each (id,
    # text, written_at, anchor_id, passes_before) — shown per call after their
    # anchor, never written to `messages`, folded into the question at the exit.
    react_turn_notes: list[dict[str, Any]]


class AgentMessagesState(TypedDict):
    """
    Minimal state schema for create_agent with message truncation.

    This state is specifically designed for LangGraph's create_agent() prebuilt.
    It extends the standard agent state with our custom message truncation reducer
    to prevent memory explosion during ReAct iterations.

    Why separate from MessagesState?
    - create_agent requires specific schema (messages + is_last_step + remaining_steps)
    - MessagesState includes extra fields (metadata, routing_history, etc.) not needed by agent
    - Cleaner separation: Graph-level state vs Agent-level state

    Truncation Strategy:
    - Uses add_messages_with_truncate reducer (100K tokens, fallback 50 messages)
    - Prevents exponential memory growth during tool iterations
    - Critical for agents with large tool responses (e.g., contacts lists)

    Attributes:
        messages: Conversation history with automatic truncation via reducer.
        is_last_step: Indicates if recursion limit reached (managed by LangGraph).
        remaining_steps: Number of remaining iterations before limit (managed by LangGraph).

    Usage:
        agent_graph = create_agent(
            model=llm,
            tools=tools,
            state_schema=AgentMessagesState,  # Enables truncation
        )

    References:
        - LangGraph docs: state_schema parameter
        - LangGraph source: create_agent required keys
        - ADR 008 Addendum: State Truncation Critical Fix
    """

    messages: Annotated[list[BaseMessage], add_messages_with_truncate]
    is_last_step: bool
    remaining_steps: int


def create_initial_state(
    user_id: uuid.UUID,
    session_id: str,
    run_id: str,
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    user_language: str | None = None,
    oauth_scopes: list[str] | None = None,
    personality_instruction: str | None = None,
    user_display_name: str | None = None,
) -> MessagesState:
    """
    Create initial empty state for a new conversation with user preferences.

    Args:
        user_id: User UUID.
        session_id: Session identifier.
        run_id: Unique run identifier for tracing.
        user_timezone: User's IANA timezone (default: "Europe/Paris").
        user_language: User's language code (default: the declared language).
        oauth_scopes: OAuth scopes from active connectors (default: empty list).
        personality_instruction: LLM personality prompt instruction (default: None = use default).
        user_display_name: User's friendly first name for sender/signature context
            (default: None = unknown).

    Returns:
        Initial MessagesState with metadata, user preferences, and schema version.

    Example:
        >>> state = create_initial_state(
        ...     user_id=uuid4(),
        ...     session_id="session_123",
        ...     run_id="run_456",
        ...     user_timezone="America/New_York",
        ...     user_language="en",
        ...     oauth_scopes=["https://www.googleapis.com/auth/contacts.readonly"]
        ... )
    """
    return MessagesState(
        messages=[],
        metadata={
            FIELD_USER_ID: str(user_id),
            FIELD_SESSION_ID: session_id,
            FIELD_RUN_ID: run_id,
        },
        routing_history=[],
        agent_results={},
        orchestration_plan=None,
        execution_plan=None,  # ExecutionPlan from planner (Phase 5)
        planner_metadata=None,  # Planner metadata for streaming (Phase 5)
        planner_error=None,  # Planner error/warning for streaming (Phase 5)
        current_turn_id=0,  # Start at turn 0
        session_id=session_id,  # Session identifier for context isolation (Phase 5)
        user_timezone=user_timezone,  # User's IANA timezone for temporal context
        user_language=resolve_language(
            user_language
        ),  # User's language code for localized responses
        user_display_name=user_display_name,  # Friendly first name for sender/signature context
        personality_instruction=personality_instruction,  # LLM personality prompt instruction
        oauth_scopes=oauth_scopes or [],  # OAuth scopes from active connectors
        _schema_version=CURRENT_SCHEMA_VERSION,  # Use constant for consistency
        completed_steps={},  # Phase 5.2B-asyncio: Parallel execution step results
        validation_result=None,  # Phase 8: Plan validation result
        plan_approved=None,  # Phase 8: Plan approval decision
        plan_rejection_reason=None,  # Phase 8: Plan rejection reason
        # Phase 2 OPTIMPLAN: Semantic Validation (Issue #60)
        semantic_validation=None,  # SemanticValidationResult from semantic_validator_node
        clarification_response=None,  # User response to clarification question
        clarification_field=None,  # Field for which clarification was asked (e.g., "subject")
        needs_replan=False,  # Flag to trigger planner regeneration after clarification
        replan_instructions=None,  # Instructions for planner when replanning (from approval_gate)
        exclude_sub_agent_tools=False,  # F6: Not excluded on initial state
        planner_iteration=0,  # Counter for clarification iterations (max: PLANNER_MAX_REPLANS setting)
        content_final_replacement=None,  # Phase 5.5: Post-processed content replacement
        last_action_turn_id=None,  # Context resolution: Last turn with agent execution
        turn_type=None,  # Context resolution: Turn type classification
        resolved_context=None,  # Context resolution: Resolved reference context
        detected_intent=None,  # Semantic intent from SemanticIntentDetector (action|detail|search|list|full)
        registry={},  # Data Registry: Registry for rich frontend rendering (empty at start)
        current_turn_registry=None,  # Data Registry: Current turn registry items
        shown_items=[],  # ADR-367 amendment: what the answers showed, per turn
        plan_choice=None,  # ADR-367 amendment: « which one? » before a plan acts
        # Data Registry LOT 4.3: Draft/Critique HITL support
        pending_draft_critique=None,  # PendingDraftInfo from parallel_executor
        pending_drafts_queue=[],  # The drafts still to be reviewed after this one
        pending_drafts_grouped=False,  # ADR-288: a pre-approved FOR_EACH lot only
        confirmed_drafts=[],  # ADR-288: decisions banked along a sequence
        draft_action_result=None,  # User decision: confirm/edit/cancel with details
        held_plan=None,  # Spec D7: steps waiting for the person's answer
        executed_drafts={},  # Spec D7: drafts the resume executed
        draft_edit_iteration=0,  # Replay-safe EDIT loop pass counter
        draft_clarification_question=None,  # Clarify question for the next payload
        for_each_hitl_ctx=None,  # Replay-safe FOR_EACH HITL context
        for_each_cancelled=False,  # FOR_EACH bulk-cancel flag
        cancellation_reason=None,  # FOR_EACH cancellation reason
        # HITL Dispatch: Tool Confirmation
        pending_tool_confirmation=None,  # ToolConfirmationContext from tool executor
        tool_confirmation_result=None,  # User decision: confirm/cancel
        # LLM-Native Semantic Architecture: Context Loader (Phase 0)
        working_query=None,  # Enriched query after context resolution
        working_query_english=None,  # Semantic Pivot: English intent for tool matching
        context_resolutions=[],  # List of resolutions applied
        context_confidence=1.0,  # Default high confidence
        # LLM-Native Semantic Architecture: Semantic Agent (Phase 2)
        filtered_tools=[],  # Tool names selected by semantic matching
        react_max_iterations_effective=None,  # ADR-238 adaptive budget (None = fixed cap)
        react_script_runs=0,  # ADR-249 script budget consumed this turn
        pending_tool_calls=[],  # Tool calls awaiting execution
        # LLM-Native Semantic Architecture: HITL Tool Gate (Phase 3)
        approved_tool_calls=[],  # Tools approved for execution
        tool_approval_required=False,  # Whether HITL was needed
        # LLM-Native Semantic Architecture: Tool Executor (Phase 4)
        tool_results=[],  # Results from executed tools
        execution_errors=[],  # Errors from failed tool executions
        # V3 Architecture: Query Intelligence State
        query_intelligence=None,  # QueryIntelligence from router_node_v3 for planner
        tool_selection_result=None,  # ToolSelectionResult from router_node_v3 for debug panel
        planning_result=None,  # PlanningResult from planner_node_v3 for debug panel
        # Knowledge Enrichment (Brave Search)
        knowledge_enrichment_result=None,  # Enrichment result for debug panel
        # Memory Injection debug (debug panel tuning)
        memory_injection_debug=None,  # Memory injection metrics for debug panel
        # RAG Spaces debug (debug panel)
        rag_injection_debug=None,  # RAG injection metrics for debug panel
        # Journal Injection debug (debug panel)
        journal_injection_debug=None,  # Journal injection metrics for debug panel
        journal_planner_injection_debug=None,  # Journal planner injection metrics for debug panel
        # Personal Journals deferred self-evaluation (ADR-079)
        injected_journal_ids=None,  # IDs of journal entries injected at this turn
        injected_journal_revisions=None,
        # Context Compaction (F4)
        compaction_summary=None,  # Last compaction summary
        compaction_count=0,  # Compactions performed
        compaction_debug=None,  # Debug panel: last compaction details
        # Initiative Phase (ADR-062)
        initiative_iteration=0,
        initiative_results=[],
        initiative_skipped_reason=None,
        initiative_suggestion=None,
        initiative_followups=None,
        # ReAct Execution Mode (ADR-070)
        execution_mode=None,
        exchange_rhythm=None,
        react_agent_result=None,
        react_tool_names=[],
        react_hitl_map={},
        react_start_time=None,
        react_system_blocks=[],
        # The loop's accumulators (iteration, reasoning seconds, tool seconds,
        # productive iterations, call digests) start where every turn restarts:
        # ONE declaration, next to the predicate that reads them. Listing them
        # here by hand is how the initial state and the turn reset drifted apart
        # (ADR-256 amendment, 2026-09-11).
        **react_turn_reset(),
    )


def validate_state_consistency(state: MessagesState) -> list[str]:
    """
    Validate state consistency and detect corruption early.

    This function performs comprehensive state validation following LangGraph v1.0
    best practices. It checks for internal consistency between state fields to
    prevent cascading errors downstream.

    Validations:
    1. **Turn ID Consistency**: Ensures agent_results keys don't reference future turns
    2. **Plan-Result Alignment**: Verifies agent results match orchestration plan
    3. **Key Format Validation**: Checks agent_results keys follow "turn_id:agent_name" format
    4. **Orphan Detection**: Finds agent results without corresponding orchestration plan
    5. **Negative Turn Detection**: Prevents invalid negative turn_id values

    Args:
        state: Current MessagesState to validate.

    Returns:
        List of validation issues (empty list = valid state).

    Usage:
        >>> issues = validate_state_consistency(state)
        >>> if issues:
        ...     logger.error("state_validation_failed", issues=issues)
        ...     raise StateValidationError(issues)

    Best Practice (LangGraph v1.0):
        Call this function at critical checkpoints:
        - After router_node execution
        - Before response_node execution
        - After state updates in reducers

    Example Issues:
        - "Future turn detected: 5:contacts_agent (current=3)"
        - "Unexpected agent results: {'emails_agent'} (not in plan)"
        - "Invalid agent_results key format: 'contacts_no_turn_id'"
        - "Negative turn_id detected: -1"

    Note:
        This function is non-destructive (read-only). It only reports issues
        without modifying state. Use for defensive programming and debugging.
    """
    issues = []

    # Extract state fields
    turn_id = state.get("current_turn_id", 0)
    agent_results = state.get("agent_results", {})
    plan = state.get("orchestration_plan")

    # Validation 1: Check for negative turn_id
    if turn_id < 0:
        issues.append(f"Negative turn_id detected: {turn_id}")

    # Validation 2: Validate agent_results key format and turn_id consistency
    for key in agent_results.keys():
        if ":" not in key:
            issues.append(
                f"Invalid agent_results key format: '{key}' (expected 'turn_id:agent_name')"
            )
            continue

        parts = key.split(":", 1)
        if len(parts) != 2:
            issues.append(f"Invalid agent_results key format: '{key}' (malformed composite key)")
            continue

        try:
            result_turn_id = int(parts[0])
            agent_name = parts[1]

            # Check for future turn_ids
            if result_turn_id > turn_id:
                issues.append(f"Future turn detected: {key} (current_turn_id={turn_id})")

            # Check for empty agent names
            if not agent_name:
                issues.append(f"Empty agent name in key: '{key}'")

        except ValueError:
            issues.append(f"Invalid turn_id in key: '{key}' (turn_id must be integer)")

    # Validation 3: Check plan-result alignment (if plan exists)
    if plan and hasattr(plan, "agents_to_call"):
        expected_agents = set(plan.agents_to_call)

        # Extract agent names from current turn results only
        current_turn_results = {
            key.split(":", 1)[1]
            for key in agent_results.keys()
            if ":" in key and key.split(":", 1)[0] == str(turn_id)
        }

        # Check for unexpected agents (results without plan entry)
        unexpected = current_turn_results - expected_agents
        if unexpected:
            issues.append(
                f"Unexpected agent results for turn {turn_id}: {unexpected} "
                f"(not in orchestration plan: {expected_agents})"
            )

    # Validation 4: Check messages field exists and is valid
    messages = state.get("messages")
    if messages is None:
        issues.append("Missing 'messages' field in state")
    elif not isinstance(messages, list):
        issues.append(f"Invalid 'messages' type: {type(messages).__name__} (expected list)")

    # Validation 5: Check metadata field exists
    metadata = state.get(FIELD_METADATA)
    if metadata is None:
        issues.append("Missing 'metadata' field in state")
    elif not isinstance(metadata, dict):
        issues.append(f"Invalid 'metadata' type: {type(metadata).__name__} (expected dict)")

    return issues


# ============================================================================
# SCHEMA MIGRATION FUNCTIONS (LangGraph v1.0 Best Practice)
# ============================================================================

CURRENT_SCHEMA_VERSION = "1.4"  # ADR-169/170: ReAct system blocks, compute budget, loop guard


def get_state_schema_version(state: MessagesState) -> str:
    """
    Get schema version from state.

    Args:
        state: State to check.

    Returns:
        Schema version string (e.g., "1.0"). Returns "0.0" for legacy states.
    """
    return state.get("_schema_version", "0.0")


def needs_migration(state: MessagesState) -> bool:
    """
    Check if state needs schema migration.

    Args:
        state: State to check.

    Returns:
        True if state schema is older than current schema.
    """
    current_version = get_state_schema_version(state)
    return current_version != CURRENT_SCHEMA_VERSION


def migrate_state_to_current(state: MessagesState) -> MessagesState:
    """
    Migrate state to current schema version.

    This function applies all necessary migrations to bring an old state
    to the current schema version. Migrations are idempotent and safe.

    Args:
        state: State to migrate (may be modified in-place).

    Returns:
        Migrated state with current schema version.

    Migration Path:
        0.0 (legacy) → 1.0 (add _schema_version field)
        1.0 → 1.1 (F4: add compaction_summary, compaction_count)
        1.1 → 1.2 (ADR-070: add ReAct execution mode fields)

    Usage:
        >>> # After loading state from checkpoint
        >>> if needs_migration(state):
        ...     logger.info("migrating_state", from_version=get_state_schema_version(state))
        ...     state = migrate_state_to_current(state)

    Note:
        Always test migrations with production checkpoint data before deploying.
    """
    current_version = get_state_schema_version(state)

    logger.info(
        "state_migration_check",
        current_version=current_version,
        target_version=CURRENT_SCHEMA_VERSION,
    )

    # Migration: 0.0 → 1.0 (add _schema_version field)
    if current_version == "0.0":
        logger.info("migrating_state_0.0_to_1.0")
        state["_schema_version"] = "1.0"
        current_version = "1.0"

    # Migration: 1.0 → 1.1 (add compaction fields — F4)
    if current_version == "1.0":
        logger.info("migrating_state_1.0_to_1.1")
        if "compaction_summary" not in state:
            state["compaction_summary"] = None
        if "compaction_count" not in state:
            state["compaction_count"] = 0
        state["_schema_version"] = "1.1"
        current_version = "1.1"

    # Migration: 1.1 → 1.2 (add ReAct execution mode fields — ADR-070)
    if current_version == "1.1":
        logger.info("migrating_state_1.1_to_1.2")
        if "execution_mode" not in state:
            state["execution_mode"] = None
        if "react_agent_result" not in state:
            state["react_agent_result"] = None
        if "react_iteration" not in state:
            state["react_iteration"] = 0
        if "react_tool_names" not in state:
            state["react_tool_names"] = []
        if "react_hitl_map" not in state:
            state["react_hitl_map"] = {}
        if "react_start_time" not in state:
            state["react_start_time"] = None
        state["_schema_version"] = "1.2"
        current_version = "1.2"

    # Migration: 1.2 → 1.3 (replay-safe HITL keys — ADR-092 — + sender identity)
    if current_version == "1.2":
        logger.info("migrating_state_1.2_to_1.3")
        if "for_each_hitl_ctx" not in state:
            state["for_each_hitl_ctx"] = None
        if "for_each_cancelled" not in state:
            state["for_each_cancelled"] = False
        if "cancellation_reason" not in state:
            state["cancellation_reason"] = None
        if "draft_edit_iteration" not in state:
            state["draft_edit_iteration"] = 0
        if "draft_clarification_question" not in state:
            state["draft_clarification_question"] = None
        if "user_display_name" not in state:
            state["user_display_name"] = None
        state["_schema_version"] = "1.3"
        current_version = "1.3"

    # Migration: 1.3 → 1.4 (ReAct system blocks + compute budget + loop guard)
    # Additive and fail-open: a turn resumed from an older checkpoint restarts
    # with a fresh compute budget and an empty digest table rather than being
    # cut short by state it never had.
    if current_version == "1.3":
        logger.info("migrating_state_1.3_to_1.4")
        if "react_system_blocks" not in state:
            state["react_system_blocks"] = []
        if "react_elapsed_seconds" not in state:
            state["react_elapsed_seconds"] = 0.0
        if "react_call_digests" not in state:
            state["react_call_digests"] = {}
        state["_schema_version"] = "1.4"
        current_version = "1.4"

    # Verify final version
    if current_version != CURRENT_SCHEMA_VERSION:
        logger.error(
            "state_migration_incomplete",
            final_version=current_version,
            expected_version=CURRENT_SCHEMA_VERSION,
        )

    return state

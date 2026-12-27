"""
HITL Dispatch Node - Generic Human-in-the-Loop Dispatcher.

Routes pending HITL requests to appropriate handlers based on type.
Supports multiple HITL interaction types with priority ordering.

Architecture:
    1. Check pending HITL requests in priority order:
       - Draft Critique (highest priority)
       - Tool Confirmation (lowest priority)
    2. Dispatch to appropriate handler
    3. Return state updates from handler

Which of several shown items the person meant is asked BEFORE planning, by its
own node (``reference_disambiguation_node``, ADR-367): an action is never
planned on an item nobody chose.

Flow:
    TaskOrchestrator → HitlDispatchNode → [DraftCritique | ToolConfirmation]
                                        ↓
                               interrupt() → User Decision → Resume
                                        ↓
                               State update → Next node

References:
    - draft_critique_node.py: Original draft critique implementation
    - ToolConfirmationInteraction: HITL for tools without drafts

Created: 2025-12-23
"""

from __future__ import annotations

import time
from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from src.core.config import settings
from src.core.i18n import resolve_language
from src.core.i18n_drafts import get_draft_preview_labels
from src.core.i18n_hitl import HitlMessages
from src.domains.agents.draft_destination import published_entries
from src.domains.agents.drafts.models import is_persons_own_act
from src.domains.agents.drafts.own_acts import person_acted
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.draft_edit import edited
from src.domains.agents.nodes.draft_preapproval import decide_draft
from src.domains.agents.nodes.draft_sequence import (
    STATE_KEY_CONFIRMED_DRAFTS,
    STATE_KEY_DRAFT_ACTION_RESULT,
    STATE_KEY_DRAFT_CLARIFICATION_QUESTION,
    STATE_KEY_DRAFT_EDIT_ITERATION,
    STATE_KEY_PENDING_DRAFT_CRITIQUE,
    STATE_KEY_PENDING_DRAFTS_GROUPED,
    STATE_KEY_PENDING_DRAFTS_QUEUE,
    advance_sequence,
    decision_entry,
    reviewed_as_a_lot,
    settle,
)
from src.domains.agents.nodes.draft_standing import answer_by_standing
from src.domains.agents.nodes.draft_type_changes import DRAFT_TYPE_TO_TOOL, TYPE_TO_DELETE
from src.domains.agents.orchestration.parallel_executor import PendingDraftInfo
from src.domains.agents.services.hitl.draft_modifier import is_editable
from src.domains.agents.services.hitl.protocols import HitlInteractionType
from src.domains.agents.utils.state_tracking import track_state_updates
from src.infrastructure.observability.decorators import track_metrics
from src.infrastructure.observability.metrics_agents import (
    agent_node_duration_seconds,
    agent_node_executions_total,
)

logger = structlog.get_logger(__name__)

# ============================================================================
# STATE KEYS
# ============================================================================

# Draft Critique: the keys live with the sequence rules (ADR-288) and are
# re-exported here for the node's readers.

# Tool Confirmation (new)
STATE_KEY_PENDING_TOOL_CONFIRMATION = "pending_tool_confirmation"
STATE_KEY_TOOL_CONFIRMATION_RESULT = "tool_confirmation_result"


# ============================================================================
# HELPER FUNCTIONS - DRAFT CRITIQUE
# ============================================================================


def _build_draft_critique_payload(
    pending_draft: PendingDraftInfo,
    user_language: str | None = None,
    batch_total: int = 1,
    batch_drafts: list[dict[str, Any]] | None = None,
    clarification_question: str | None = None,
    sequence_index: int = 1,
    sequence_total: int = 1,
    sequence_drafts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Build interrupt payload for draft critique HITL.

    The payload structure is compatible with StreamingService which will:
    1. Detect action_requests[type="draft_critique"]
    2. Create DraftCritiqueInteraction via registry
    3. Stream the contextual review question (generated via LLM for single,
       static for batch)
    4. Wait for user action (confirm/edit/cancel)

    Args:
        pending_draft: Draft information from parallel_executor (first item)
        user_language: User's language for question generation
        batch_total: Total number of items in batch (1 = single draft, >1 = batch)
        batch_drafts: All draft contents for batch display (when batch_total > 1)
        clarification_question: Question produced by a previous "clarify"
            decision, surfaced with the re-presented draft so the user knows
            what to specify (previously logged but never shown).
        sequence_index: 1-based position of this draft in a sequence of
            independent drafts reviewed one at a time (ADR-288).
        sequence_total: Number of drafts in that sequence (1 = alone).
        sequence_drafts: Every draft of the sequence, in order — carried by
            the FIRST interrupt only, for the summary the person reads before
            the first card (ADR-289).

    Returns:
        Interrupt payload for HITL processing
    """
    action_request: dict[str, Any] = {
        "type": "draft_critique",
        "draft_id": pending_draft.draft_id,
        "draft_type": pending_draft.draft_type,
        "draft_content": pending_draft.draft_content,
        "registry_ids": pending_draft.registry_ids,
        "tool_name": pending_draft.tool_name,
        "step_id": pending_draft.step_id,
    }

    # Batch context: passes all draft contents for static batch confirmation
    if batch_total > 1:
        action_request["batch_total"] = batch_total
        action_request["batch_drafts"] = batch_drafts or []

    # Sequence context (ADR-288): this draft is one of several independent
    # ones, each asked on its own — the position is shown, nothing else is.
    if sequence_total > 1:
        action_request["sequence_index"] = sequence_index
        action_request["sequence_total"] = sequence_total
        if sequence_index == 1 and sequence_drafts:
            action_request["sequence_drafts"] = sequence_drafts

    # What the last edit could not do, said above the card it left (ADR-132).
    if pending_draft.edit_notice:
        action_request["edit_notice"] = pending_draft.edit_notice

    # Clarify follow-up: unknown fields are ignored by older frontends, so
    # this is additive-only for the interrupt consumers.
    if clarification_question:
        action_request["clarification_question"] = clarification_question

    return {
        "action_requests": [action_request],
        "generate_question_streaming": True,
        "user_language": resolve_language(user_language),
        "hitl_type": HitlInteractionType.DRAFT_CRITIQUE.value,
    }


async def _answerable(
    draft: PendingDraftInfo, decision: dict[str, Any], language: str
) -> dict[str, Any]:
    """The decision as the node acts on it: an answer the draft cannot take says so.

    Two answers are never run as they are given; each becomes the clarification that tells
    the person what the card takes, and the card comes back as it was, under the edit
    loop's own bound:

    - an ``edit`` of a draft nothing of which is editable. Most draft types show what
      stands elsewhere — a page's own form, the hosts a script asks for, a record about to
      be deleted (``draft_modifier.is_editable``); asking the modifier's model anyway spent
      a call that changed nothing and showed the same card again without a word;
    - a ``confirm`` of a draft only the person's own ACT answers (``PERSONS_OWN_ACTS``: a
      browser page they take and give back) that the server did not see done
      (``own_acts.person_acted``). « Yes » typed or spoken beside the card proves nothing,
      and running it told a model the person had acted when they had not.

    Args:
        draft: The pending draft.
        decision: The decision as it was read.
        language: The person's language.

    Returns:
        The decision, or the ``clarify`` that says what the card takes.
    """
    action, draft_type = decision.get("action"), draft.draft_type
    if action == "edit" and not is_editable(draft_type, draft.draft_content):
        logger.info("hitl_dispatch_draft_not_editable", draft_type=draft_type)
        question = HitlMessages.get_draft_not_editable(language)
    elif (
        action == "confirm"
        and is_persons_own_act(draft_type)
        and not await person_acted(draft_type, draft.draft_content)
    ):
        logger.info("hitl_dispatch_own_act_not_attested", draft_type=draft_type)
        question = get_draft_preview_labels(language)[f"{draft_type}_still_waits"]
    else:
        return decision
    return {**decision, "action": "clarify", "clarification_question": question}


def _process_draft_action(
    decision_data: dict[str, Any],
    pending_draft: PendingDraftInfo,
) -> tuple[str, dict[str, Any] | None, str | None]:
    """
    Process user's draft action decision.

    Args:
        decision_data: User decision from interrupt resume
        pending_draft: Original draft information

    Returns:
        Tuple (action, updated_content, error_message)
    """
    action = decision_data.get("action", "cancel")
    draft_id = decision_data.get("draft_id", pending_draft.draft_id)

    if draft_id != pending_draft.draft_id:
        logger.warning(
            "draft_action_id_mismatch",
            expected_id=pending_draft.draft_id,
            received_id=draft_id,
        )
        return "cancel", None, f"Draft ID mismatch: expected {pending_draft.draft_id}"

    if action == "confirm":
        logger.info(
            "draft_action_confirmed",
            draft_id=draft_id,
            draft_type=pending_draft.draft_type,
        )
        return "confirm", None, None

    elif action == "edit":
        updated_content = decision_data.get("updated_content", {})
        if not updated_content:
            return "edit", pending_draft.draft_content, None
        logger.info(
            "draft_action_edited",
            draft_id=draft_id,
            draft_type=pending_draft.draft_type,
            updated_fields=list(updated_content.keys()),
        )
        from src.core.card_composition import preserve_composition_binding

        return (
            "edit",
            preserve_composition_binding(pending_draft.draft_content, updated_content),
            None,
        )

    elif action == "cancel":
        logger.info(
            "draft_action_cancelled",
            draft_id=draft_id,
            draft_type=pending_draft.draft_type,
        )
        return "cancel", None, None

    else:
        logger.warning(
            "draft_action_unknown",
            draft_id=draft_id,
            action=action,
        )
        return "cancel", None, f"Unknown action: {action}"


# ============================================================================
# HELPER FUNCTIONS - TOOL CONFIRMATION
# ============================================================================


def _build_tool_confirmation_payload(
    pending_confirmation: dict[str, Any],
    user_language: str | None = None,
) -> dict[str, Any]:
    """
    Build interrupt payload for tool confirmation HITL.

    Args:
        pending_confirmation: ToolConfirmationContext from tool executor
        user_language: User's language for question generation

    Returns:
        Interrupt payload for HITL processing
    """
    return {
        "action_requests": [
            {
                "type": "tool_confirmation",
                "tool_name": pending_confirmation.get("tool_name", ""),
                "tool_args": pending_confirmation.get("tool_args", {}),
                "confirmation_message": pending_confirmation.get("confirmation_message", ""),
                "step_id": pending_confirmation.get("step_id"),
            }
        ],
        "generate_question_streaming": True,
        "user_language": resolve_language(user_language),
        "hitl_type": HitlInteractionType.TOOL_CONFIRMATION.value,
    }


def _process_tool_confirmation_decision(
    decision_data: dict[str, Any],
    pending_confirmation: dict[str, Any],
) -> tuple[str, str | None]:
    """
    Process user's tool confirmation decision.

    Args:
        decision_data: User decision from interrupt resume
        pending_confirmation: Original confirmation context

    Returns:
        Tuple (action, error_message)
    """
    action = decision_data.get("action", "cancel")

    if action == "confirm":
        logger.info(
            "tool_confirmation_confirmed",
            tool_name=pending_confirmation.get("tool_name"),
        )
        return "confirm", None

    elif action == "cancel":
        logger.info(
            "tool_confirmation_cancelled",
            tool_name=pending_confirmation.get("tool_name"),
        )
        return "cancel", None

    else:
        logger.warning(
            "tool_confirmation_unknown_action",
            action=action,
        )
        return "cancel", f"Unknown action: {action}"


# ============================================================================
# STATE TRACKING
# ============================================================================


# ============================================================================
# HITL DISPATCH NODE
# ============================================================================


@track_metrics(
    node_name="hitl_dispatch",
    duration_metric=agent_node_duration_seconds,
    counter_metric=agent_node_executions_total,
    log_execution=True,
    log_errors=True,
)
async def hitl_dispatch_node(state: MessagesState, config: RunnableConfig) -> dict[str, Any]:
    """
    HITL Dispatch Node - Routes to appropriate HITL handler.

    Checks pending HITL requests in priority order:
    1. Draft Critique (highest)
    2. Tool Confirmation (lowest) - only confirm when all context is clear

    NOTE: Tool approval is always enabled (no kill switch).

    Args:
        state: Graph state with potential pending HITL requests
        config: LangGraph configuration

    Returns:
        State update with appropriate result key set
    """
    start_time = time.time()

    user_language = resolve_language(state.get("user_language"))

    # =========================================================================
    # PRIORITY 1: Draft Critique
    # =========================================================================
    pending_draft_data = state.get(STATE_KEY_PENDING_DRAFT_CRITIQUE)
    if pending_draft_data:
        # ADR-418: the person's grants are read in an execution of their own, before
        # the card's — the one a resume replays never reads them.
        standing = await answer_by_standing(state, pending_draft_data)
        if standing is not None:
            return standing
        return await _handle_draft_critique(
            state, pending_draft_data, user_language, start_time, config
        )

    # =========================================================================
    # PRIORITY 2: Tool Confirmation
    # =========================================================================
    pending_confirmation = state.get(STATE_KEY_PENDING_TOOL_CONFIRMATION)
    if pending_confirmation:
        return await _handle_tool_confirmation(
            state, pending_confirmation, user_language, start_time
        )

    # No pending HITL requests - pass through
    logger.debug("hitl_dispatch_no_pending_requests")
    return {}


async def _handle_draft_critique(
    state: MessagesState,
    pending_draft_data: dict[str, Any],
    user_language: str,
    start_time: float,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Handle draft critique HITL flow with iterative modification support.

    Replay-safe single-pass design (2026-07): LangGraph re-executes the whole
    node on every resume — past ``interrupt()`` calls return their cached
    decisions but everything else re-runs live. The previous in-node while
    loop therefore RE-RAN every past ``modifier.modify()`` LLM call (temp>0)
    on each resume: the confirmed draft could differ from the one the user
    saw, at O(n²) LLM cost.

    Now each node execution performs exactly ONE interrupt:

    1. Present the pending draft (from state) for validation.
    2. Terminal decisions (confirm / cancel / unknown / max-iterations) return
       a ``draft_action_result`` and clear the loop state — unchanged
       behaviour.
    3. Non-terminal decisions (edit / replan / clarify) run their side effect
       ONCE, then return a state update carrying the new pending draft and the
       incremented ``draft_edit_iteration``; ``route_from_hitl_dispatch``
       self-loops back here. The modified draft is checkpointed BEFORE the
       next interrupt, so a resume replays nothing but the current interrupt.
    """
    if isinstance(pending_draft_data, dict):
        pending_draft = PendingDraftInfo(**pending_draft_data)
    else:
        pending_draft = pending_draft_data

    logger.info(
        "hitl_dispatch_draft_critique",
        draft_id=pending_draft.draft_id,
        draft_type=pending_draft.draft_type,
    )

    # Loop state lives in the graph state (replay-safe self-loop).
    # Safety limit: max iterations = max items possible in a request.
    max_iterations = settings.api_max_items_per_request
    edit_iteration = state.get(STATE_KEY_DRAFT_EDIT_ITERATION) or 0
    iteration = edit_iteration + 1  # 1-based, for logs (parity with the old loop)

    # Every terminal result (``_settle``) and every step of a sequence
    # (``_advance_sequence``) clears the loop state so the next draft starts
    # fresh.

    # Max iterations reached - safety cancel (clear queue too)
    if edit_iteration >= max_iterations:
        logger.warning(
            "hitl_dispatch_draft_max_iterations",
            draft_id=pending_draft.draft_id,
            max_iterations=max_iterations,
        )
        reason = "Maximum modification iterations reached"
        result = settle(state, decision_entry(pending_draft, "cancel", reason), drop_reason=reason)
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result

    # Build and send interrupt — exactly ONE interrupt per node execution.
    # A pre-approved lot (FOR_EACH) is shown whole and confirmed whole; any
    # other queue is a SEQUENCE: this draft alone, with its position (ADR-288).
    drafts_queue = state.get(STATE_KEY_PENDING_DRAFTS_QUEUE, [])
    grouped = reviewed_as_a_lot(state)
    batch_total = 1 + len(drafts_queue) if grouped else 1
    listed = published_entries([pending_draft.model_dump(), *drafts_queue])
    banked_count = len(state.get(STATE_KEY_CONFIRMED_DRAFTS) or [])
    sequence_total = 1 if grouped else banked_count + 1 + len(drafts_queue)
    interrupt_payload = _build_draft_critique_payload(
        pending_draft,
        user_language,
        batch_total=batch_total,
        batch_drafts=listed if grouped else None,
        clarification_question=state.get(STATE_KEY_DRAFT_CLARIFICATION_QUESTION),
        sequence_index=banked_count + 1,
        sequence_total=sequence_total,
        # The summary is read once: before the first draft, on its first showing
        # — a re-presentation after an edit or a clarification repeats nothing.
        sequence_drafts=listed if banked_count == 0 and edit_iteration == 0 else None,
    )
    # The one interrupt of this node execution — unless the person already
    # approved this exact draft on their ticket (ADR-276 lot 7).
    decision_data = await decide_draft(pending_draft, interrupt_payload)
    # Said with the card they just answered: no later one repeats it.
    pending_draft = pending_draft.model_copy(update={"edit_notice": None})

    elapsed_time = time.time() - start_time
    logger.info(
        "hitl_dispatch_draft_decision_received",
        draft_id=pending_draft.draft_id,
        action=decision_data.get("action") if decision_data else None,
        iteration=iteration,
        latency_seconds=elapsed_time,
    )

    # Handle no decision
    if not decision_data:
        reason = "No decision received"
        result = settle(state, decision_entry(pending_draft, "cancel", reason), drop_reason=reason)
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result

    # An answer the draft cannot take is answered, never run: an edit of what nothing can
    # change, a « yes » where only the person's own act gives the answer.
    decision_data = await _answerable(pending_draft, decision_data, user_language)
    action = decision_data.get("action", "cancel")
    # ADR-288: a queue that is not a pre-approved lot is walked one draft at a
    # time — a decision on the draft on screen presents the next one.
    sequence_continues = bool(drafts_queue) and not grouped

    # === CONFIRM: bank it and ask the next, or execute what was decided ===
    if action == "confirm":
        current = decision_entry(pending_draft, "confirm")
        result = advance_sequence(state, current) if sequence_continues else settle(state, current)
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result

    # === CANCEL: this draft only in a sequence; the whole lot otherwise ===
    elif action == "cancel":
        reason = decision_data.get("reason", "User cancelled")
        current = decision_entry(pending_draft, "cancel", reason)
        result = (
            advance_sequence(state, current)
            if sequence_continues
            else settle(state, current, drop_reason=reason)
        )
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result

    # === REPLAN: User wants a different action type (LLM classifier detected) ===
    elif action == "replan":
        new_type = TYPE_TO_DELETE.get(pending_draft.draft_type)
        if new_type:
            logger.info(
                "hitl_draft_type_changed_via_replan",
                draft_id=pending_draft.draft_id,
                from_type=pending_draft.draft_type,
                to_type=new_type,
                instructions_length=len(decision_data.get("modification_instructions", "")),
            )
            pending_draft = PendingDraftInfo(
                draft_id=pending_draft.draft_id,
                draft_type=new_type,
                draft_content=pending_draft.draft_content,
                draft_summary="",
                registry_ids=pending_draft.registry_ids,
                tool_name=DRAFT_TYPE_TO_TOOL.get(new_type, pending_draft.tool_name),
                step_id=pending_draft.step_id,
            )
        else:
            logger.warning(
                "hitl_replan_no_target_type",
                draft_id=pending_draft.draft_id,
                draft_type=pending_draft.draft_type,
            )
        # Self-loop: persist the (possibly retyped) draft and re-present it on
        # the next node execution — checkpointed before the next interrupt.
        result = {
            STATE_KEY_PENDING_DRAFT_CRITIQUE: pending_draft.model_dump(),
            STATE_KEY_DRAFT_EDIT_ITERATION: iteration,
            STATE_KEY_DRAFT_CLARIFICATION_QUESTION: None,
        }
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result

    # === EDIT: Modify the draft and re-present for validation ===
    elif action == "edit":
        # The modifier runs ONCE; what it could not do is said, the card kept (draft_edit).
        result = await edited(
            state,
            pending_draft,
            decision_data.get("modification_instructions", ""),
            user_language=user_language,
            config=config,
            iteration=iteration,
        )
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result

    # === CLARIFY: Ask user to clarify their request ===
    elif action == "clarify":
        from src.domains.agents.prompts import get_hitl_clarification_generic_message

        clarification_question = decision_data.get(
            "clarification_question"
        ) or get_hitl_clarification_generic_message(user_language)
        logger.info(
            "hitl_dispatch_draft_clarification_needed",
            draft_id=pending_draft.draft_id,
            clarification_question_length=len(clarification_question),
            iteration=iteration,
        )
        # Self-loop: the question is persisted and surfaced with the
        # re-presented draft on the next interrupt payload (it used to be
        # logged and silently dropped).
        result = {
            STATE_KEY_PENDING_DRAFT_CRITIQUE: pending_draft.model_dump(),
            STATE_KEY_DRAFT_EDIT_ITERATION: iteration,
            STATE_KEY_DRAFT_CLARIFICATION_QUESTION: clarification_question,
        }
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result

    else:
        # Unknown action - treat as cancel (clear queue too)
        logger.warning(
            "hitl_dispatch_draft_unknown_action",
            draft_id=pending_draft.draft_id,
            action=action,
            iteration=iteration,
        )
        reason = f"Unknown action: {action}"
        result = settle(state, decision_entry(pending_draft, "cancel", reason), drop_reason=reason)
        track_state_updates(state, result, "hitl_dispatch", pending_draft.draft_id)
        return result


async def _handle_tool_confirmation(
    state: MessagesState,
    pending_confirmation: dict[str, Any],
    user_language: str,
    start_time: float,
) -> dict[str, Any]:
    """Handle tool confirmation HITL flow."""
    logger.info(
        "hitl_dispatch_tool_confirmation",
        tool_name=pending_confirmation.get("tool_name"),
    )

    # Build and send interrupt
    interrupt_payload = _build_tool_confirmation_payload(pending_confirmation, user_language)
    decision_data = interrupt(interrupt_payload)

    elapsed_time = time.time() - start_time
    logger.info(
        "hitl_dispatch_confirmation_decision_received",
        action=decision_data.get("action") if decision_data else None,
        latency_seconds=elapsed_time,
    )

    # Handle no decision
    if not decision_data:
        no_decision_result: dict[str, Any] = {
            STATE_KEY_TOOL_CONFIRMATION_RESULT: {
                "action": "cancel",
                "reason": "No decision received",
            },
            STATE_KEY_PENDING_TOOL_CONFIRMATION: None,
        }
        track_state_updates(state, no_decision_result, "hitl_dispatch")
        return no_decision_result

    # Process decision
    action, error = _process_tool_confirmation_decision(decision_data, pending_confirmation)

    result: dict[str, Any] = {STATE_KEY_PENDING_TOOL_CONFIRMATION: None}

    if action == "confirm":
        result[STATE_KEY_TOOL_CONFIRMATION_RESULT] = {
            "action": "confirm",
            "tool_name": pending_confirmation.get("tool_name"),
            "tool_args": pending_confirmation.get("tool_args"),
        }
    elif action == "cancel":
        result[STATE_KEY_TOOL_CONFIRMATION_RESULT] = {
            "action": "cancel",
            "reason": error or "User cancelled",
        }

    track_state_updates(state, result, "hitl_dispatch")
    return result


# ============================================================================
# EXPORT
# ============================================================================

__all__ = [
    "hitl_dispatch_node",
    # State keys
    "STATE_KEY_PENDING_DRAFT_CRITIQUE",
    "STATE_KEY_PENDING_DRAFTS_QUEUE",
    "STATE_KEY_PENDING_DRAFTS_GROUPED",
    "STATE_KEY_CONFIRMED_DRAFTS",
    "STATE_KEY_DRAFT_ACTION_RESULT",
    "STATE_KEY_PENDING_TOOL_CONFIRMATION",
    "STATE_KEY_TOOL_CONFIRMATION_RESULT",
]

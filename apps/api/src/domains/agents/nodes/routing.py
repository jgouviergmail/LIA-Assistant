"""
Routing functions of the agent graph.

This module holds the conditional routing functions the graph uses to decide
the transitions between nodes.

Updated: 2026-01-11 - Added replanned plan validation enforcement
"""

from typing import Literal

import structlog

from src.core.debug_observation import observe
from src.domains.agents.analysis.query_intelligence_helpers import get_qi_attr
from src.domains.agents.constants import (
    NODE_APPROVAL_GATE,
    NODE_CLARIFICATION,
    NODE_PLANNER,
    NODE_RESPONSE,
    NODE_SEMANTIC_VALIDATOR,
    NODE_TASK_ORCHESTRATOR,
    STATE_KEY_EXECUTION_PLAN,
    STATE_KEY_NEEDS_REPLAN,
    STATE_KEY_PLAN_APPROVED,
    STATE_KEY_PLANNER_ITERATION,
    STATE_KEY_REPLAN_INSTRUCTIONS,
    STATE_KEY_SEMANTIC_VALIDATION,
    STATE_KEY_VALIDATION_RESULT,
)
from src.domains.agents.effects.decisions import note_plan, note_stop_reason
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.plan_resume import resume_due
from src.domains.agents.nodes.react_call_resume import answer_resumes_loop
from src.domains.agents.orchestration.plan_link_check import unadmitted_links
from src.domains.agents.orchestration.plan_predicates import approval_is_refused
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan
from src.infrastructure.observability.metrics_langgraph import (
    langgraph_conditional_edges_total,
    langgraph_node_transitions_total,
)

logger = structlog.get_logger(__name__)


def _validation_reason(
    execution_plan: ExecutionPlan | None,
    *,
    requires_hitl: bool,
    is_multi_domain: bool,
    planner_iteration: int,
    is_mutation_intent: bool,
) -> str | None:
    """Why a plan must pass the semantic validator before it runs, or None.

    Args:
        execution_plan: The planner's plan.
        requires_hitl: A step's manifest asks for approval (a mutation).
        is_multi_domain: The request spans several domains.
        planner_iteration: How many times the plan was re-planned this turn.
        is_mutation_intent: The analyzer read the request as a mutation.

    Returns:
        The first reason that applies, in this order — a destructive action; the
        complexity of several domains; a replan, validated again (FIX 2026-01-11);
        a mutation intent with no approval-bearing step, likely an incomplete plan
        (FIX 2026-01-11); a chained value the runtime guard would refuse for its
        meaning, re-planned with the fields that pass before it is lost at execution
        (ADR-335, ADR-346) — or None, and the plan runs at no validation cost.
    """
    if requires_hitl:
        return "requires_hitl"
    if is_multi_domain:
        return "multi_domain"
    if planner_iteration > 0:
        return "replanned_iteration"
    if is_mutation_intent:
        return "mutation_intent_no_hitl_tool"
    if execution_plan is not None and unadmitted_links(execution_plan):
        return "unadmitted_link"
    return None


def route_from_planner(
    state: MessagesState,
) -> Literal["approval_gate", "task_orchestrator", "response"]:
    """
    Route from the planner to approval_gate, task_orchestrator or response.

    Routes to response when:
    - the planner produced no valid plan (step_count == 0)
    - i.e. a conversational request that escaped the first routing, or no
      tool applies to the request

    Routes to approval_gate (→ semantic_validator) when:
    0. the planner asked for an early clarification (insufficient content, no plan yet)
    1. validation_result.requires_hitl = True (mutations with hitl_required in the manifests)
    2. the plan spans several domains (> 1 domain) → complexity that calls for
       semantic validation
    3. the plan is a replanned iteration (planner_iteration > 0) — a replan is
       validated again
    4. the request is a mutation but the plan holds no HITL tool — likely an
       incomplete plan
    5. the plan chains a value the runtime guard would refuse for its meaning
       (``plan_link_check.unadmitted_links``, ADR-335) — rejected and re-planned
       before execution instead of lost at it

    The semantic_validator checks the semantic coherence of complex plans:
    - CARDINALITY_MISMATCH: "all my contacts" → a plan that handles only one
    - SCOPE_OVERFLOW/UNDERFLOW: a plan doing more or less than asked
    - DANGEROUS_AMBIGUITY: a risky action on vague input
    - GHOST_DEPENDENCY: a reference to a step that does not exist
    - WRONG_PARAMETERS: a chained field whose meaning the parameter does not accept

    Note: the simple multi-step case (search→details within 1 domain) is NOT
    included: the pattern is very common and needs no LLM validation.

    Args:
        state: Graph state with validation_result and query_intelligence

    Returns:
        "response" when there is no valid plan,
        "approval_gate" when semantic validation is required,
        otherwise "task_orchestrator"
    """
    validation_result = state.get(STATE_KEY_VALIDATION_RESULT)
    execution_plan = state.get(STATE_KEY_EXECUTION_PLAN)

    plan_id = execution_plan.plan_id if execution_plan else None
    step_count = len(execution_plan.steps) if execution_plan and execution_plan.steps else 0

    # ADR-263 lot 6: the turn's record learns how big its plan was. Silent
    # outside a turn — this function also runs in tests and probes.
    note_plan(step_count)

    # === STEP 0: Check for early clarification (before plan exists) ===
    # If planner set semantic_validation.requires_clarification=True without generating
    # a plan (early insufficient content detection), route to semantic_validator
    # which will forward to clarification_node.
    semantic_validation = state.get(STATE_KEY_SEMANTIC_VALIDATION)
    if semantic_validation:
        requires_clarification = (
            semantic_validation.get("requires_clarification", False)
            if isinstance(semantic_validation, dict)
            else getattr(semantic_validation, "requires_clarification", False)
        )
        if requires_clarification:
            logger.info(
                "route_from_planner_early_clarification",
                plan_id=plan_id,
                step_count=step_count,
                reason="Early insufficient content detection requires clarification",
            )

            langgraph_conditional_edges_total.labels(
                edge_name="route_from_planner",
                decision="approval_gate",
            ).inc()

            langgraph_node_transitions_total.labels(
                from_node=NODE_PLANNER,
                to_node=NODE_SEMANTIC_VALIDATOR,
            ).inc()

            return "approval_gate"

    # === STEP 1: Route to response if no valid plan ===
    # This handles cases where:
    # 1. Planner couldn't generate steps (no applicable tools)
    # 2. Conversational query that slipped through routing
    # The validator and the gate would have nothing to check on a plan with no
    # step; the response answers the request directly.
    if step_count == 0:
        logger.info(
            "route_from_planner_no_plan_to_response",
            plan_id=plan_id,
            reason="Planner generated 0 steps, routing to conversational response",
        )

        langgraph_conditional_edges_total.labels(
            edge_name="route_from_planner",
            decision="response",
        ).inc()

        langgraph_node_transitions_total.labels(
            from_node=NODE_PLANNER,
            to_node=NODE_RESPONSE,
        ).inc()

        return "response"

    # Determine if the plan is multi-domain (true complexity)
    # Uses centralized helper for object/dict access
    domains = get_qi_attr(state, "domains", default=[])
    is_multi_domain = len(domains) > 1

    # FIX 2026-01-11: Check if this is a replanned iteration
    # Replanned plans MUST go through semantic validation to verify the replan
    # addresses the original issues. Without this, bad replans bypass validation.
    planner_iteration = state.get(STATE_KEY_PLANNER_ITERATION, 0)

    # FIX 2026-01-11: Detect mutation intent mismatch
    # If original intent was mutation but plan has no mutation tool → bad replan
    is_mutation_intent = get_qi_attr(state, "is_mutation_intent", default=False)

    requires_hitl = bool(validation_result and validation_result.requires_hitl)
    validation_reason = _validation_reason(
        execution_plan,
        requires_hitl=requires_hitl,
        is_multi_domain=is_multi_domain,
        planner_iteration=planner_iteration,
        is_mutation_intent=is_mutation_intent,
    )

    if validation_reason is not None:
        logger.info(
            "route_from_planner_to_approval_gate",
            plan_id=plan_id,
            requires_hitl=requires_hitl,
            is_multi_domain=is_multi_domain,
            step_count=step_count,
            validation_reason=validation_reason,
            planner_iteration=planner_iteration,
            is_mutation_intent=is_mutation_intent,
        )

        # PHASE 2.5 - LangGraph Observability: Track conditional edge decision
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_planner",
            decision="approval_gate",
        ).inc()

        # Track node transition
        langgraph_node_transitions_total.labels(
            from_node=NODE_PLANNER,
            to_node=NODE_APPROVAL_GATE,
        ).inc()

        return "approval_gate"

    # Single-domain plan without mutation → direct execution
    logger.info(
        "route_from_planner_to_task_orchestrator",
        plan_id=plan_id,
        requires_hitl=False,
        is_multi_domain=is_multi_domain,
        step_count=step_count,
        planner_iteration=planner_iteration,
        is_mutation_intent=is_mutation_intent,
    )

    # PHASE 2.5 - LangGraph Observability: Track conditional edge decision
    langgraph_conditional_edges_total.labels(
        edge_name="route_from_planner",
        decision="task_orchestrator",
    ).inc()

    # Track node transition
    langgraph_node_transitions_total.labels(
        from_node=NODE_PLANNER,
        to_node=NODE_TASK_ORCHESTRATOR,
    ).inc()

    return "task_orchestrator"


def route_from_approval_gate(
    state: MessagesState,
) -> Literal["task_orchestrator", "response", "planner"]:
    """
    Route from approval_gate to task_orchestrator, response or planner.

    Unless the plan was explicitly refused (plan_approved = False), routes to
    task_orchestrator to run it: an approval nobody gave (None, ADR-263) runs
    like an approval, and a plan with no step goes to response instead.

    Two branches are defensive — no live path reaches them today: needs_replan
    routes to planner (an answer that adds information reaches the planner
    through route_from_semantic_validator, and a confirmation writes
    needs_replan=False), and an explicit refusal routes to response (a
    cancelled clarification exits to response before the gate).

    Args:
        state: Graph state with the plan_approved and needs_replan flags

    Returns:
        - "task_orchestrator" unless refused (and the plan has steps)
        - "planner" when a REPLAN was asked for
        - "response" otherwise (a refusal, or a plan with no step)
    """
    # An absent key is no verdict, like the router's None: only False refuses.
    plan_approved = state.get(STATE_KEY_PLAN_APPROVED)
    needs_replan = state.get(STATE_KEY_NEEDS_REPLAN, False)
    execution_plan = state.get(STATE_KEY_EXECUTION_PLAN)

    # DIAGNOSTIC: Log execution_plan type for HITL resumption debugging
    # If execution_plan is a dict instead of ExecutionPlan, checkpoint restore failed
    if execution_plan is not None:
        execution_plan_type = type(execution_plan).__name__
        if execution_plan_type == "dict":
            logger.error(
                "route_from_approval_gate_execution_plan_is_dict",
                plan_approved=plan_approved,
                execution_plan_type=execution_plan_type,
                execution_plan_keys=(
                    list(execution_plan.keys()) if isinstance(execution_plan, dict) else None
                ),
                msg="ExecutionPlan not restored from checkpoint - HITL resumption will fail",
            )
            # Attempt recovery: treat as None to route to response with error
            execution_plan = None

    plan_id = execution_plan.plan_id if execution_plan else None

    # Case 1: REPLAN requested - return to planner to regenerate
    if needs_replan:
        replan_instructions = state.get(STATE_KEY_REPLAN_INSTRUCTIONS, "")
        logger.info(
            "route_from_approval_gate_to_planner",
            plan_id=plan_id,
            needs_replan=True,
            has_instructions=bool(replan_instructions),
        )

        # PHASE 2.5 - LangGraph Observability: Track conditional edge decision
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_approval_gate",
            decision="planner",
        ).inc()

        # Track node transition
        langgraph_node_transitions_total.labels(
            from_node=NODE_APPROVAL_GATE,
            to_node=NODE_PLANNER,
        ).inc()

        return "planner"

    # Case 2: Plan approved - execution
    # ADR-263: only an EXPLICIT refusal blocks. ``None`` means no verdict was
    # produced — the plan runs, exactly as it did when the gate invented a
    # ``True``; what changed is that the state no longer claims an approval
    # nobody gave.
    if not approval_is_refused(plan_approved):
        # LOT 6 FIX: Safety check - block execution of empty plans
        # An empty plan (0 steps) should NEVER be executed
        # This happens when max_iterations bypass kicks in with incomplete clarification
        step_count = len(execution_plan.steps) if execution_plan and execution_plan.steps else 0
        if step_count == 0:
            # DIAGNOSTIC: Log why execution_plan is empty/None for HITL debugging
            # Common causes:
            # 1. execution_plan is None - checkpoint not restored properly
            # 2. execution_plan.steps is empty - planner generated empty plan
            # 3. execution_plan is dict - Pydantic model not restored from JSON
            logger.warning(
                "route_from_approval_gate_empty_plan_blocked",
                plan_id=plan_id,
                step_count=0,
                execution_plan_is_none=execution_plan is None,
                execution_plan_type=type(execution_plan).__name__ if execution_plan else "NoneType",
                msg="Empty plan not refused, but execution blocked - routing to response. "
                "If execution_plan is None, checkpoint restore may have failed during HITL resumption.",
            )

            langgraph_conditional_edges_total.labels(
                edge_name="route_from_approval_gate",
                decision="response",
            ).inc()

            langgraph_node_transitions_total.labels(
                from_node=NODE_APPROVAL_GATE,
                to_node=NODE_RESPONSE,
            ).inc()

            return "response"

        logger.info(
            "route_from_approval_gate_to_task_orchestrator",
            plan_id=plan_id,
            approved=True,
            step_count=step_count,
        )

        # PHASE 2.5 - LangGraph Observability: Track conditional edge decision
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_approval_gate",
            decision="task_orchestrator",
        ).inc()

        # Track node transition
        langgraph_node_transitions_total.labels(
            from_node=NODE_APPROVAL_GATE,
            to_node=NODE_TASK_ORCHESTRATOR,
        ).inc()

        return "task_orchestrator"

    # Case 3: Plan rejected - response
    logger.info(
        "route_from_approval_gate_to_response",
        plan_id=plan_id,
        approved=False,
    )

    # PHASE 2.5 - LangGraph Observability: Track conditional edge decision
    langgraph_conditional_edges_total.labels(
        edge_name="route_from_approval_gate",
        decision="response",
    ).inc()

    # Track node transition
    langgraph_node_transitions_total.labels(
        from_node=NODE_APPROVAL_GATE,
        to_node=NODE_RESPONSE,
    ).inc()

    return "response"


def route_from_clarification(
    state: MessagesState,
) -> Literal["semantic_validator", "response"]:
    """Route after clarification_node: cancelled flow exits to response.

    Lot 1 Phase 0: a cancel intent during clarification aborts the flow
    (plan-rejection contract) instead of looping back through the
    validator → planner → validator cycle. The signal is the self-cleaning
    ``clarification_cancelled`` flag inside semantic_validation — set True
    only by the abort branch of clarification_node and explicitly reset to
    False on every normal clarification pass, so a stale value from an
    earlier turn can never divert a later clarification.

    Args:
        state: Graph state after clarification_node ran.

    Returns:
        "response" when the user cancelled, "semantic_validator" otherwise
        (the historical fixed edge).
    """
    semantic_validation = state.get(STATE_KEY_SEMANTIC_VALIDATION)
    if isinstance(semantic_validation, dict):
        cancelled = bool(semantic_validation.get("clarification_cancelled", False))
    else:
        cancelled = bool(getattr(semantic_validation, "clarification_cancelled", False))

    if cancelled:
        logger.info(
            "route_from_clarification_cancelled",
            decision="response",
        )
        return "response"
    return "semantic_validator"


def route_from_semantic_validator(
    state: MessagesState,
) -> Literal["approval_gate", "clarification", "planner"]:
    """
    Route from semantic_validator to approval_gate, clarification or planner.

    The cases, in the order the code tests them:
    1. ``plan_approved is True`` — the person confirmed in a clarification →
       approval_gate. Only True skips: the router writes None at every turn
       start, and ADR-263 reads None as « no verdict », never as an approval.
    2. ``needs_replan`` — the person's answer added information → planner,
       whatever the iteration count (their answer is always processed).
    3. ``planner_iteration > PLANNER_MAX_REPLANS`` → approval_gate: the bound
       of the validator ↔ planner loop, clarification bypassed.
    4. No semantic validation result → approval_gate.
    5. ``requires_clarification`` → clarification (HITL interrupt).
    6. An invalid plan the planner can fix → planner (auto-replan).
    7. Otherwise → approval_gate.

    Args:
        state: Graph state with the semantic_validation result

    Returns:
        "approval_gate", "clarification" or "planner", as above.

    Notes:
        - needs_replan is set by clarification_node after the user's answer
        - planner_iteration is incremented by the semantic validator on an
          auto-replan; the planner raises it to 1 when it processes an answer
        - the cycle: planner → validator → clarification → (needs_replan) →
          planner → validator
    """
    semantic_validation = state.get(STATE_KEY_SEMANTIC_VALIDATION)
    planner_iteration = state.get(STATE_KEY_PLANNER_ITERATION, 0)
    needs_replan = state.get(STATE_KEY_NEEDS_REPLAN, False)

    # Protection feedback loop: Use configurable max replans
    # Issue #60 Fix: Was hardcoded to 3, now uses planner_max_replans setting
    from src.core.config import get_settings

    settings = get_settings()
    max_iterations = settings.planner_max_replans

    # =========================================================================
    # BUG FIX 2025-12-07: Handle plan_approved flag for confirmation-only issues
    # =========================================================================
    # When user confirms a destructive operation (DANGEROUS_AMBIGUITY), clarification_node
    # sets plan_approved=True instead of needs_replan=True. This means the plan was
    # correct and user confirmed to proceed - skip re-validation and go to approval_gate.
    # Without this, semantic_validator would re-detect the same issue → infinite loop.
    # =========================================================================
    plan_approved = state.get(STATE_KEY_PLAN_APPROVED, False)
    # Only the person's EXPLICIT confirmation (clarification_node writes True)
    # skips the verdict. The router resets the flag to None at every turn, so
    # reading None as « not refused » here sent EVERY fresh turn to the approval
    # gate from 2026-09-05 (ADR-263) on: the validator's clarification and
    # auto-replan verdicts were computed and never read. The validator's own
    # skip lost the same reading on 2026-09-19; this is its twin. ADR-263's
    # three-valued reading belongs to route_from_approval_gate, where a falsy
    # value REFUSES — here a truthy one SKIPS.
    if plan_approved is True:
        logger.info(
            "route_from_semantic_validator_plan_approved",
            plan_approved=True,
            planner_iteration=planner_iteration,
            msg="User confirmed plan via clarification, proceeding to approval_gate",
        )

        langgraph_conditional_edges_total.labels(
            edge_name="route_from_semantic_validator",
            decision="approval_gate",
        ).inc()

        langgraph_node_transitions_total.labels(
            from_node=NODE_SEMANTIC_VALIDATOR,
            to_node=NODE_APPROVAL_GATE,
        ).inc()

        return "approval_gate"

    # =========================================================================
    # Case 2: needs_replan=True - User responded to clarification (HIGHEST PRIORITY)
    # =========================================================================
    # BUG FIX 2026-01-14: Check needs_replan FIRST, before max_iterations
    # When user responds to clarification, clarification_node sets needs_replan=True.
    # We MUST route to planner to process the user's response, regardless of:
    # - max_iterations (user deserves to have their response processed)
    # - requires_clarification (stale from previous validation)
    # Without this fix: max_iterations bypass prevents processing user's last response
    # =========================================================================
    if needs_replan:
        logger.info(
            "route_from_semantic_validator_to_planner_needs_replan",
            planner_iteration=planner_iteration,
            needs_replan=True,
            msg="User responded to clarification, routing to planner to process response",
        )

        langgraph_conditional_edges_total.labels(
            edge_name="route_from_semantic_validator",
            decision="planner",
        ).inc()

        langgraph_node_transitions_total.labels(
            from_node=NODE_SEMANTIC_VALIDATOR,
            to_node=NODE_PLANNER,
        ).inc()

        return "planner"

    # =========================================================================
    # Case 3: Max iterations - bypass clarification/auto-replan
    # =========================================================================
    # Only checked AFTER needs_replan, because user's explicit response
    # should always be processed. This prevents auto-replan loops only.
    #
    # BUG FIX 2026-01-18: Use > instead of >= to allow max_replans iterations.
    # If max_replans=2, we want to allow 2 replans (iterations 1 and 2).
    # The counter is incremented AFTER validation fails, so:
    #   - iteration=1: first replan (1 > 2? No → replan allowed)
    #   - iteration=2: second replan (2 > 2? No → replan allowed)
    #   - iteration=3: third replan (3 > 2? Yes → BYPASS)
    # =========================================================================
    if planner_iteration > max_iterations:
        logger.warning(
            "route_from_semantic_validator_max_iterations_bypass",
            planner_iteration=planner_iteration,
            max_iterations=max_iterations,
            msg="Max iterations reached, routing to approval_gate",
        )

        langgraph_conditional_edges_total.labels(
            edge_name="route_from_semantic_validator",
            decision="approval_gate",
        ).inc()

        langgraph_node_transitions_total.labels(
            from_node=NODE_SEMANTIC_VALIDATOR,
            to_node=NODE_APPROVAL_GATE,
        ).inc()

        return "approval_gate"

    # =========================================================================
    # From here: planner_iteration <= max_iterations AND needs_replan=False
    # =========================================================================

    # Case 4: No semantic validation result - fallback to approval
    if not semantic_validation:
        logger.warning(
            "route_from_semantic_validator_no_validation_result",
            msg="No semantic_validation in state, routing to approval_gate",
        )

        langgraph_conditional_edges_total.labels(
            edge_name="route_from_semantic_validator",
            decision="approval_gate",
        ).inc()

        langgraph_node_transitions_total.labels(
            from_node=NODE_SEMANTIC_VALIDATOR,
            to_node=NODE_APPROVAL_GATE,
        ).inc()

        return "approval_gate"

    # =========================================================================
    # Extract validation data once (DRY)
    # =========================================================================
    if hasattr(semantic_validation, "model_dump"):
        validation_dict = semantic_validation.model_dump()
    elif hasattr(semantic_validation, "__dataclass_fields__"):
        from dataclasses import asdict

        validation_dict = asdict(semantic_validation)
    elif isinstance(semantic_validation, dict):
        validation_dict = semantic_validation
    else:
        validation_dict = semantic_validation if hasattr(semantic_validation, "get") else {}

    requires_clarification = validation_dict.get("requires_clarification", False)
    is_valid = validation_dict.get("is_valid", True)

    # =========================================================================
    # Case 5: Clarification required (new problem detected by semantic_validator)
    # =========================================================================
    # Only reached if:
    # - needs_replan=False (user hasn't responded yet, checked in Case 2)
    # - planner_iteration <= max_iterations (checked in Case 3)
    # This means semantic_validator detected a NEW problem requiring user input.
    # =========================================================================
    if requires_clarification:
        execution_plan = state.get(STATE_KEY_EXECUTION_PLAN)
        plan_id = execution_plan.plan_id if execution_plan else None
        logger.info(
            "route_from_semantic_validator_to_clarification",
            plan_id=plan_id,
            requires_clarification=True,
            planner_iteration=planner_iteration,
            question_count=len(validation_dict.get("clarification_questions", [])),
        )

        langgraph_conditional_edges_total.labels(
            edge_name="route_from_semantic_validator",
            decision="clarification",
        ).inc()

        langgraph_node_transitions_total.labels(
            from_node=NODE_SEMANTIC_VALIDATOR,
            to_node=NODE_CLARIFICATION,
        ).inc()

        return "clarification"

    # =========================================================================
    # Case 6: Auto-replan - Issues found but Planner can self-correct
    # =========================================================================
    # SemanticValidator ↔ Planner dialogue without user interruption
    # Note: planner_iteration <= max_iterations already guaranteed by Case 3
    # =========================================================================
    if not is_valid and not requires_clarification:
        execution_plan = state.get(STATE_KEY_EXECUTION_PLAN)
        plan_id = execution_plan.plan_id if execution_plan else None
        issues = validation_dict.get("issues", [])
        logger.info(
            "route_from_semantic_validator_auto_replan",
            plan_id=plan_id,
            is_valid=False,
            requires_clarification=False,
            planner_iteration=planner_iteration,
            issue_count=len(issues),
            msg="Semantic validator found fixable issues, returning to planner for auto-correction",
        )

        langgraph_conditional_edges_total.labels(
            edge_name="route_from_semantic_validator",
            decision="planner",
        ).inc()

        langgraph_node_transitions_total.labels(
            from_node=NODE_SEMANTIC_VALIDATOR,
            to_node=NODE_PLANNER,
        ).inc()

        return "planner"

    # =========================================================================
    # Case 7: Validation OK - proceed to approval
    # =========================================================================
    execution_plan = state.get(STATE_KEY_EXECUTION_PLAN)
    plan_id = execution_plan.plan_id if execution_plan else None
    logger.info(
        "route_from_semantic_validator_to_approval_gate",
        plan_id=plan_id,
        requires_clarification=False,
        is_valid=is_valid,
    )

    langgraph_conditional_edges_total.labels(
        edge_name="route_from_semantic_validator",
        decision="approval_gate",
    ).inc()

    langgraph_node_transitions_total.labels(
        from_node=NODE_SEMANTIC_VALIDATOR,
        to_node=NODE_APPROVAL_GATE,
    ).inc()

    return "approval_gate"


def route_from_hitl_dispatch(
    state: MessagesState,
) -> Literal["hitl_dispatch", "react_execute_tools", "task_orchestrator", "initiative"]:
    """Route after the HITL dispatch node (NODE_DRAFT_CRITIQUE = "hitl_dispatch").

    Self-loop while a draft critique is still pending: non-terminal decisions
    (edit / replan / clarify) persist the updated draft in state and return
    WITHOUT a draft_action_result — the node must run again to present the
    next interrupt. This is the replay-safety backbone: one interrupt per
    node execution, the modified draft checkpointed before the next one
    (previously an in-node while-loop re-ran every past modifier.modify()
    LLM call on each resume).

    Terminal decisions (confirm / cancel / max-iterations) clear
    pending_draft_critique — identical to the historical fixed edge to
    initiative. Entity disambiguation and tool confirmation are one-shot
    handlers that never set pending_draft_critique, so they always route to
    initiative exactly as before.

    Spec 2026-10-29 D7: when steps of the plan WAIT for these answers, the
    settled sequence goes back to the orchestrator, which executes the
    confirmed drafts and runs the waiting steps on their real results — the
    FOR_EACH confirmation's own way back (``route_from_for_each_confirm``).
    So does every answer to a question a step of the plan asked — a tool
    call, a resumed step's draft — so the step reports its act's real result
    (ADR-368 §10). The orchestrator's own predicate decides (``resume_due``):
    entered with no decision, it would run the whole plan again.

    Args:
        state: Current graph state.

    ADR-059 amendment (k): an act a ReAct call asked as one step of a journey is
    answered back to the tools node, which executes the decision and lets that
    call run its next part (``react_call_resume.answer_due``) — the loop it
    belongs to is not over. So are the drafts of a ReAct message that carried
    other calls, or whose turn has more to tell than its cards (ADR-288
    amendment 2026-12-12): the tools node executes the decisions, then the calls
    that waited for them run (``react_call_resume.answer_resumes_loop``, the one
    door read here).

    Returns:
        "draft_critique" (self-loop) while a draft is pending; the tools node or
        the orchestrator when the answer resumes what asked; else "initiative".
    """
    decision: Literal["hitl_dispatch", "react_execute_tools", "task_orchestrator", "initiative"]
    if state.get("pending_draft_critique"):
        decision = "hitl_dispatch"
    elif answer_resumes_loop(state):
        decision = "react_execute_tools"
    elif resume_due(state):
        decision = "task_orchestrator"
    else:
        decision = "initiative"
    langgraph_conditional_edges_total.labels(
        edge_name="route_from_hitl_dispatch", decision=decision
    ).inc()
    return decision


def route_from_for_each_confirm(
    state: MessagesState,
) -> Literal["for_each_confirm", "task_orchestrator", "initiative"]:
    """Route after the FOR_EACH bulk-confirmation node.

    Three outcomes, all read from the state written by the node:

    - ctx approved  → back to task_orchestrator, which resumes execution from
      the persisted pre-executed context (no provider re-fetch);
    - ctx still pending (EDIT decision filtered the items) → self-loop, the
      node presents the filtered list in a NEW interrupt (replay-safety: the
      LLM filter result was checkpointed before this routing decision);
    - ctx cleared (reject / all-excluded / max-iterations cancel) → initiative,
      the same terminal destination the historical in-orchestrator cancel had.

    Args:
        state: Current graph state.

    Returns:
        Next node name.
    """
    from src.core.constants import NODE_INITIATIVE
    from src.domains.agents.constants import NODE_FOR_EACH_CONFIRM, NODE_TASK_ORCHESTRATOR

    ctx = state.get("for_each_hitl_ctx")
    if isinstance(ctx, dict):
        decision = NODE_TASK_ORCHESTRATOR if ctx.get("approved") else NODE_FOR_EACH_CONFIRM
    else:
        decision = NODE_INITIATIVE

    langgraph_conditional_edges_total.labels(
        edge_name="route_from_for_each_confirm",
        decision=decision,
    ).inc()
    return decision


def route_from_initiative(state: MessagesState) -> Literal["initiative", "response"]:
    """Route from initiative node.

    Routes back to initiative if actions were executed AND iteration budget remains.
    Otherwise routes to response for final synthesis.

    When initiative_enabled=False, the initiative node returns {} (pass-through)
    and this function routes to response immediately.

    Args:
        state: Current graph state.

    Returns:
        Next node name.
    """
    from src.core.config import settings
    from src.core.constants import (
        NODE_INITIATIVE,
        STATE_KEY_INITIATIVE_ITERATION,
        STATE_KEY_INITIATIVE_RESULTS,
    )

    if not settings.initiative_enabled:
        return NODE_RESPONSE

    # ReAct mode (ADR-070): single post-finalize enrichment pass — there is no
    # orchestrator loop to re-evaluate against, so always proceed to response
    # (never loop back to initiative, regardless of actions_executed).
    if state.get("execution_mode") == "react":
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_initiative",
            decision=NODE_RESPONSE,
        ).inc()
        return NODE_RESPONSE

    iteration = state.get(STATE_KEY_INITIATIVE_ITERATION, 0)
    if iteration <= 0:
        return NODE_RESPONSE

    results = state.get(STATE_KEY_INITIATIVE_RESULTS, [])
    if results and iteration < settings.initiative_max_iterations:
        last = results[-1]
        if last.get("actions_executed", 0) > 0:
            langgraph_conditional_edges_total.labels(
                edge_name="route_from_initiative",
                decision=NODE_INITIATIVE,
            ).inc()
            return NODE_INITIATIVE

    langgraph_conditional_edges_total.labels(
        edge_name="route_from_initiative",
        decision=NODE_RESPONSE,
    ).inc()
    return NODE_RESPONSE


# ============================================================================
# ReAct Execution Mode Routing (ADR-070)
# ============================================================================


def route_from_react_call_model(
    state: MessagesState,
) -> Literal["react_call_model", "react_execute_tools", "react_finalize", "react_recovery"]:
    """Route after ReAct LLM call: continue the loop on its calls, else finalize.

    Finalizes on every stop condition of the one predicate (``react_exit_reason``):
    1. Max iterations — prevents infinite loops
    2. The compute and tool budgets — prevent slow calls from accumulating
    3. A model output the provider cut at its budget (ADR-275, amended) or
       declined to give (ADR-310, amended) — never an answer nor a plan, and
       never written to the thread

    Otherwise a reply the provider PAUSED goes back to the model as is: the turn
    is unfinished, and sending it back continues it (ADR-404 amendment).

    The budget counts the loop's own COMPUTE time, not wall clock (ADR-170).
    Wall clock was wrong for a graph that can be interrupted: ``interrupt()``
    raises, so the node never returns and never refreshes any timestamp, and
    ``Command(resume=…)`` re-enters at that node — the router, which is where the
    turn-start reset lives, does not replay. An approval the user took longer than
    ``react_agent_timeout_seconds`` to grant therefore ended the resumed turn at
    the very next routing: the final AIMessage still carried ``tool_calls`` and no
    content, so ``react_agent_result.final_message`` came back empty, the response
    node's ReAct bypass did not trigger, and the turn was silently re-synthesised
    by a second LLM call. Measured: 2.01 s of wall clock for 0.0102 s of compute.

    Args:
        state: Current graph state with messages and react_iteration.

    Returns:
        Next node name.
    """

    from src.core.config import settings
    from src.domains.agents.constants import (
        NODE_REACT_CALL_MODEL,
        NODE_REACT_FINALIZE,
        NODE_REACT_RECOVERY,
    )

    last_message = state["messages"][-1] if state.get("messages") else None
    iteration = state.get("react_iteration", 0)

    # Safety limit 1: prevent infinite loops. ADR-238: the effective budget
    # is per-turn (domain-span adaptive) with the configured max as ceiling;
    # None = the historical fixed cap.
    from src.domains.agents.utils.react_budget import (
        MODEL_OUTPUT_STOPS,
        react_exit_reason,
        react_iteration_budget,
    )

    iteration_budget = react_iteration_budget(state)
    exit_reason = react_exit_reason(state)
    observe(
        "snapshot",
        "react_limit",
        lambda: {
            "iteration": iteration,
            "iteration_budget": iteration_budget,
            "iteration_ceiling": settings.react_agent_max_iterations,
            "starting_budget": state.get("react_max_iterations_effective"),
            "productive_iterations": state.get("react_productive_iterations"),
            "compute_seconds": state.get("react_elapsed_seconds"),
            "tool_seconds": state.get("react_tool_seconds"),
            "tool_budget_seconds": settings.react_tool_budget_seconds,
            "exit_reason": exit_reason,
        },
    )
    # ADR-263 lot 8: the turn's record learns WHY it stopped short, read from
    # the one predicate that decides it — never recomputed here, which would be
    # a third opinion on the same question (ADR-248 invariant 2).
    note_stop_reason(exit_reason)
    if exit_reason == "max_iterations":
        logger.warning(
            "react_max_iterations_reached",
            iteration=iteration,
            max_iterations=iteration_budget,
            adaptive=state.get("react_max_iterations_effective") is not None,
        )
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_react_call_model",
            decision=NODE_REACT_FINALIZE,
        ).inc()
        return NODE_REACT_FINALIZE

    # Safety limit 2: the TIME budgets (see docstring — never wall clock), and a
    # model output the provider cut at its budget (ADR-275, amended) or declined
    # (ADR-310, amended).
    # Nothing charged yet means no model call has completed in this turn, so
    # there is no budget to enforce — same short-circuit the wall-clock version
    # had when react_start_time was unset.
    #
    # Written as "any reason other than the one handled above", not as a list of
    # names: ADR-256 added `tool_budget` and an `elif exit_reason ==
    # "compute_budget"` would have let it fall through to the continue branch —
    # the predicate would have said stop and the loop would have kept going.
    compute_elapsed = float(state.get("react_elapsed_seconds") or 0.0)
    tool_elapsed = float(state.get("react_tool_seconds") or 0.0)
    if exit_reason is not None:
        # A cut or declined output was logged, with its facts, where it was refused:
        # logging it here as a time budget would name the wrong cause.
        if exit_reason not in MODEL_OUTPUT_STOPS:
            # wall − charged: dominated by the HITL approval wait when the turn
            # was interrupted, graph overhead otherwise. It used to be charged to
            # the loop budget; surfacing it turns the old defect into a signal.
            # Shared helper — react_finalize logs the same quantity, and two
            # copies of this arithmetic would drift.
            from src.domains.agents.utils.react_budget import (
                react_compute_budget_seconds,
                uncharged_wall_seconds,
            )

            uncharged = uncharged_wall_seconds(state, compute_elapsed + tool_elapsed)
            logger.warning(
                "react_time_budget_exhausted",
                reason=exit_reason,
                compute_seconds=round(compute_elapsed, 1),
                tool_seconds=round(tool_elapsed, 1),
                timeout_seconds=react_compute_budget_seconds(),
                tool_budget_seconds=settings.react_tool_budget_seconds,
                uncharged_wall_seconds=uncharged,
                iteration=iteration,
            )
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_react_call_model",
            decision=NODE_REACT_FINALIZE,
        ).inc()
        return NODE_REACT_FINALIZE

    # Continue the loop on the calls of the reply: run them, or have them written again.
    from src.domains.agents.nodes.react_execution import step_for_calls

    calls_step = step_for_calls(state)
    if calls_step is not None:
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_react_call_model",
            decision=calls_step,
        ).inc()
        return calls_step

    # ADR-404 amendment: a turn the provider paused (a long server-side tool run)
    # is unfinished; sent back as is, it goes on. The budgets above still bound it,
    # and calls it carries run first: their results must follow them.
    from src.infrastructure.llm.output_truncation import is_turn_paused

    if is_turn_paused(last_message):
        logger.info("react_turn_paused_continued", iteration=iteration)
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_react_call_model",
            decision=NODE_REACT_CALL_MODEL,
        ).inc()
        return NODE_REACT_CALL_MODEL

    # ADR-310: a final answer that declares facts it could not obtain buys a
    # bounded recovery pass instead of ending the turn — ONE predicate decides.
    from src.domains.agents.nodes.react_recovery import should_recover

    if should_recover(state):
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_react_call_model",
            decision=NODE_REACT_RECOVERY,
        ).inc()
        return NODE_REACT_RECOVERY

    # No tool_calls = LLM is done reasoning → finalize
    langgraph_conditional_edges_total.labels(
        edge_name="route_from_react_call_model",
        decision=NODE_REACT_FINALIZE,
    ).inc()
    return NODE_REACT_FINALIZE


def route_from_react_execute_tools(
    state: MessagesState,
) -> Literal["react_call_model", "hitl_dispatch", "react_execute_tools", "react_finalize"]:
    """Route after ReAct tool execution: draft confirmation or continue the loop.

    When a mutation tool prepared a draft, ``react_execute_tools_node`` sets
    ``pending_draft_critique`` in state. In that case, hand off to the shared HITL
    dispatch node (the same one the pipeline uses) so the user can
    confirm/edit/cancel before the action is actually executed — instead of
    looping back to the LLM, which would otherwise report the action as done
    without it ever being performed. A message whose drafts await first runs
    what may run beside them (ADR-288 amendment 2026-12-12: ``message_goes_on``,
    the predicate the tools node decided its hand-off on). A resumed message
    that ran out of calls ends the loop without asking its model again
    (``message_concluded``). Otherwise, continue the normal ReAct loop.

    Args:
        state: Current graph state, possibly carrying ``pending_draft_critique``.

    Returns:
        ``"hitl_dispatch"`` when a draft awaits confirmation, else
        ``"react_call_model"``.
    """
    from src.domains.agents.constants import NODE_DRAFT_CRITIQUE, NODE_REACT_CALL_MODEL
    from src.domains.agents.nodes.react_execution import message_goes_on
    from src.domains.agents.nodes.react_message_handoff import (
        message_concluded,
        waits_for_answers,
    )

    goes_on = waits_for_answers(state) and message_goes_on(state)
    if state.get("pending_draft_critique") and not goes_on:
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_react_execute_tools",
            decision=NODE_DRAFT_CRITIQUE,
        ).inc()
        return NODE_DRAFT_CRITIQUE

    from src.domains.agents.nodes.react_execution import pending_calls
    from src.domains.agents.utils.react_budget import react_exit_reason

    reason = react_exit_reason(state)
    if reason is not None:
        note_stop_reason(reason)
        return "react_finalize"

    if pending_calls(state)[1]:
        return "react_execute_tools"
    if message_concluded(state):
        return "react_finalize"

    langgraph_conditional_edges_total.labels(
        edge_name="route_from_react_execute_tools",
        decision=NODE_REACT_CALL_MODEL,
    ).inc()
    return NODE_REACT_CALL_MODEL


def route_from_react_finalize(
    state: MessagesState,
) -> Literal["initiative", "response"]:
    """Route after ReAct finalize: optional Initiative enrichment, then response.

    The nominal ReAct path (the LLM stopped calling tools) lands here. When both the
    global Initiative phase and its ReAct-specific flag are enabled, route through
    NODE_INITIATIVE so the autonomous answer is enriched with proactive cross-domain
    read-only findings (ADR-062 parity for ReAct). Otherwise proceed straight to
    response — preserving the pre-feature behaviour exactly.

    The ReAct *draft* path (execute_tools -> draft_critique -> initiative) is wired
    independently and is intentionally NOT gated here, so this edge introduces zero
    change to draft turns.

    Args:
        state: Current graph state.

    Returns:
        ``"initiative"`` when ReAct-Initiative is enabled, else ``"response"``.
    """
    from src.core.config import settings
    from src.core.constants import NODE_INITIATIVE

    if settings.initiative_enabled and settings.initiative_react_enabled:
        langgraph_conditional_edges_total.labels(
            edge_name="route_from_react_finalize",
            decision=NODE_INITIATIVE,
        ).inc()
        return NODE_INITIATIVE

    langgraph_conditional_edges_total.labels(
        edge_name="route_from_react_finalize",
        decision=NODE_RESPONSE,
    ).inc()
    return NODE_RESPONSE

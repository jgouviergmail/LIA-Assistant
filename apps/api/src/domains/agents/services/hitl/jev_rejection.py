"""Recognize only a total withdrawal; every other reply uses the original classifier."""

import json
from typing import TYPE_CHECKING, Any

from src.core.context import current_tracker
from src.domains.agents.constants import HITL_DECISION_AMBIGUOUS, HITL_DECISION_REJECT
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.llm_config.jev_fallback_agreement import (
    UnappliedAnswer,
    compare_with_fallback,
)
from src.domains.llm_config.jev_gates import gate_passes
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_runtime import choose_with_jev
from src.infrastructure.llm.typesafe_client import ChoiceAnswer, ChoiceQuestion
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

if TYPE_CHECKING:
    from src.domains.chat.service import TrackingContext


def _rejection_owner() -> TrackingContext | None:
    """Only an active tracker may own this optional native decision."""
    tracker = current_tracker.get()
    context = runtime_context_if_running()
    if (
        tracker is None
        or not tracker.run_id
        or (context is not None and context.user_id != tracker.user_id)
    ):
        return None
    return tracker


def _accepted_rejection(
    attempt: DecisionAttempt,
    pending_actions: list[dict[str, Any]],
    snapshot: list[dict[str, Any]],
) -> bool:
    """Accept the bounded verdict only while the judged actions are unchanged."""
    answer = attempt.answer
    return (
        attempt.outcome == "success"
        and answer is not None
        and answer.choice == "reject_all"
        and gate_passes(attempt.thresholds, JevUsage.HITL_REJECTION, "rejection", answer.confidence)
        and pending_actions == snapshot
    )


def _refused_rejection(
    attempt: DecisionAttempt,
    pending_actions: list[dict[str, Any]],
    snapshot: list[dict[str, Any]],
) -> UnappliedAnswer | None:
    """The total withdrawal the gate alone refused: the classifier decides in its place.

    Read only for a verdict ``_accepted_rejection`` did not accept. Actions that changed
    while they were judged are another question than the one the classifier answers.
    """
    answer = attempt.answer
    if (
        attempt.outcome != "success"
        or answer is None
        or answer.choice != "reject_all"
        or pending_actions != snapshot
    ):
        return None
    # The compared term: whether the reply withdraws everything.
    return UnappliedAnswer(JevUsage.HITL_REJECTION, "rejection", answer.confidence, True)


def compare_with_classifier(unapplied: UnappliedAnswer | None, decision: str) -> None:
    """File the classifier's verdict beside the withdrawal the gate refused.

    A question sent back to the person is no verdict: it files nothing.

    Args:
        unapplied: The refused withdrawal, or ``None`` when there is none to compare.
        decision: The classifier's final decision for the same reply.
    """
    if decision != HITL_DECISION_AMBIGUOUS:
        compare_with_fallback(unapplied, decision == HITL_DECISION_REJECT)


async def try_reject_all(
    user_reply: str, pending_actions: list[dict[str, Any]]
) -> tuple[ChoiceAnswer | None, UnappliedAnswer | None]:
    """Keep the current account/run; a callback argument is never an account owner.

    Args:
        user_reply: The person's whole reply to the proposed actions.
        pending_actions: The actions the reply answers.

    Returns:
        The admitted total withdrawal, else ``None`` beside the withdrawal the gate
        refused — to hand to ``compare_with_classifier`` — when there is one.
    """
    tracker = _rejection_owner()
    if tracker is None or not pending_actions or not user_reply.strip():
        return None, None
    try:
        snapshot = json.loads(json.dumps(pending_actions, ensure_ascii=False, allow_nan=False))
    except ValueError, TypeError, RecursionError:
        return None, None

    try:
        question = ChoiceQuestion.model_validate_json(
            load_prompt("jev_hitl_rejection_question", version="v1")
        )
        attempt = await choose_with_jev(
            usage=JevUsage.HITL_REJECTION,
            user_id=tracker.user_id,
            run_id=tracker.run_id,
            state={"user_reply": user_reply, "pending_actions": snapshot},
            question=question,
        )
    except Exception as exc:  # noqa: BLE001 — optional inference must preserve the classifier
        logger.warning("jev_hitl_rejection_unavailable", error_type=type(exc).__name__)
        return None, None

    answer = attempt.answer
    selected = _accepted_rejection(attempt, pending_actions, snapshot)
    outcome = (
        "selected"
        if selected
        else ("uncertain" if attempt.outcome == "success" else attempt.outcome)
    )
    await record_action(
        tracker.user_id,
        attempt.diagnostic,
        action="selected" if selected else "fallback",
        outcome=outcome,
        target="hitl_rejected" if selected else "hitl_classifier",
        decision_labels={"selection": "Total rejection of the proposed actions"},
    )
    count_jev_outcome(JevUsage.HITL_REJECTION, outcome)
    if selected:
        return answer, None
    return None, _refused_rejection(attempt, pending_actions, snapshot)

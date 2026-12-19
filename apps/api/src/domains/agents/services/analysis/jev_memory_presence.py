"""An absence-only decision before the generative personal-reference extractor."""

from collections.abc import Sequence
from time import perf_counter

import structlog

from src.core.context import current_tracker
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
from src.infrastructure.llm.typesafe_client import ChoiceQuestion
from src.infrastructure.observability.metrics_jev import (
    jev_decision_duration_seconds,
)

logger = structlog.get_logger(__name__)


def _presence_outcome(attempt: DecisionAttempt) -> str:
    """A confident request to preserve extraction is distinct from uncertainty."""
    if attempt.outcome != "success":
        return attempt.outcome
    answer = attempt.answer
    if answer is None or not gate_passes(
        attempt.thresholds, JevUsage.MEMORY_REFERENCE_PRESENCE, "absence", answer.confidence
    ):
        return "uncertain"
    return {"absent": "no_references", "preserve": "references_preserved"}.get(
        answer.choice, "uncertain"
    )


def _unapplied_absence(attempt: DecisionAttempt, outcome: str) -> UnappliedAnswer | None:
    """The « absent » the gate refused: the extractor now decides in its place."""
    answer = attempt.answer
    if outcome != "uncertain" or answer is None or answer.choice != "absent":
        return None
    # The compared term: whether the query holds NO reference to resolve.
    return UnappliedAnswer(JevUsage.MEMORY_REFERENCE_PRESENCE, "absence", answer.confidence, True)


def compare_with_extraction(unapplied: UnappliedAnswer | None, references: Sequence[str]) -> None:
    """File what the extractor found beside the absence the gate refused.

    Called once the extractor has answered; a timeout or a failure of its own is no
    decision and files nothing.

    Args:
        unapplied: The refused absence, or ``None`` when there is none to compare.
        references: What the extractor found in the same query.
    """
    compare_with_fallback(unapplied, not references)


async def choose_no_memory_references(query: str) -> tuple[bool, UnappliedAnswer | None]:
    """Skip only extraction, preserving broad retrieval and every other query step.

    A trusted, active account tracker supplies the identity and billing owner.
    Without that context the existing extractor runs, including legacy callers.
    No names, references, permissions or execution are produced by this gate.

    Args:
        query: The person's words for the turn.

    Returns:
        Whether extraction is skipped, and the absence the gate refused — to hand to
        ``compare_with_extraction`` once the extractor has answered — or ``None``.
    """
    tracker = current_tracker.get()
    if tracker is None or not tracker.run_id:
        return False, None
    started = perf_counter()
    try:
        attempt = await choose_with_jev(
            usage=JevUsage.MEMORY_REFERENCE_PRESENCE,
            user_id=tracker.user_id,
            run_id=tracker.run_id,
            state={"query": query, "account_owner_identity_known": True},
            question=ChoiceQuestion.model_validate_json(
                load_prompt("jev_memory_reference_presence_question", version="v1")
            ),
        )
    except Exception as exc:
        logger.info("jev_memory_presence_fallback", error_type=type(exc).__name__)
        return False, None
    outcome = _presence_outcome(attempt)
    absent = outcome == "no_references"
    await record_action(
        tracker.user_id,
        attempt.diagnostic,
        action="selected" if absent else "fallback",
        outcome=outcome,
        target="memory_reference_extraction_skipped" if absent else "memory_reference_extraction",
    )
    count_jev_outcome(JevUsage.MEMORY_REFERENCE_PRESENCE, outcome)
    jev_decision_duration_seconds.labels(
        usage=JevUsage.MEMORY_REFERENCE_PRESENCE, outcome=outcome
    ).observe(perf_counter() - started)
    return absent, _unapplied_absence(attempt, outcome)

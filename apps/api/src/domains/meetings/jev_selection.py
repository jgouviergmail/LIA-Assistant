"""Native template choice; only a confident member of the owned candidate set wins."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError

from src.domains.llm_config.jev_fallback_agreement import (
    UnappliedAnswer,
    compare_with_fallback,
)
from src.domains.llm_config.jev_gates import gate_passes
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.domains.meetings.native_spend import record_selection_charge
from src.domains.meetings.prompts import MeetingPromptError, load_meeting_prompt
from src.domains.meetings.template_service import ResolvedTemplate
from src.infrastructure.llm.decision_types import DecisionAttempt, DecisionCharge
from src.infrastructure.llm.jev_debug_models import JevAction
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_runtime import choose_with_jev
from src.infrastructure.llm.typesafe_client import ChoiceQuestion
from src.infrastructure.observability.metrics_jev import (
    jev_decision_duration_seconds,
)


class _ChoicePrompt(BaseModel):
    instructions: str = Field(min_length=1, description="Versioned selection instructions.")
    no_match: str = Field(min_length=1, description="The abstention criterion.")


@dataclass(frozen=True)
class NativeTemplateSelection:
    """The optional selected template and independently accounted spend.

    Attributes:
        template: The candidate the gate admitted, or ``None``: the existing selector runs.
        charge: What the native decision cost, accounted on its own row.
        unapplied: The candidate the gate refused, to hand to ``compare_with_selector``
            once the existing selector has chosen; ``None`` when there is none.
    """

    template: ResolvedTemplate | None = None
    charge: DecisionCharge | None = None
    unapplied: UnappliedAnswer | None = None


def _refused_candidate(
    attempt: DecisionAttempt, candidate: ResolvedTemplate
) -> UnappliedAnswer | None:
    """The owned candidate the gate refused: the existing selector decides in its place."""
    answer = attempt.answer
    if attempt.outcome != "success" or answer is None:
        return None
    # The compared term: the template's reference.
    return UnappliedAnswer(
        JevUsage.MEETING_TEMPLATE, "template", answer.confidence, str(candidate.ref)
    )


def _gated_candidate[CandidateT](
    attempt: DecisionAttempt, by_key: Mapping[str, CandidateT]
) -> tuple[CandidateT | None, CandidateT | None, str]:
    """What the gate makes of an attempt: the candidate admitted, or the one refused.

    Only a member of the owned candidate set whose confidence reaches the gate is
    admitted. A key that names no owned candidate (the abstention included) is no
    match; an owned candidate below the gate is refused, and the existing selector
    decides in its place. Generic in what a candidate is: the requalification of a
    model version reads kept answers through this same function.

    Args:
        attempt: The native attempt, with the thresholds its operation retained.
        by_key: The owned candidates, by the key each was asked under.

    Returns:
        The admitted candidate, the refused owned candidate (at most one of the two
        is set) and the outcome to count.
    """
    answer = attempt.answer
    if answer is None:
        return None, None, attempt.outcome
    candidate = by_key.get(answer.choice)
    if candidate is None:
        return None, None, "no_match"
    if gate_passes(attempt.thresholds, JevUsage.MEETING_TEMPLATE, "template", answer.confidence):
        return candidate, None, attempt.outcome
    return None, candidate, "low_confidence"


def compare_with_selector(unapplied: UnappliedAnswer | None, chosen: ResolvedTemplate) -> None:
    """File the template the existing selector chose beside the candidate the gate refused.

    Called only when the selector really chose: its own fallback to the default template
    (unavailable, unknown or hesitant) is no choice and files nothing.

    Args:
        unapplied: The refused candidate, or ``None`` when there is none to compare.
        chosen: The template the existing selector chose.
    """
    compare_with_fallback(unapplied, str(chosen.ref))


async def select_template_with_jev(
    *,
    meeting_id: UUID,
    user_id: UUID,
    run_id: str,
    candidates: list[ResolvedTemplate],
    excerpt: str,
    calendar_title: str | None,
) -> NativeTemplateSelection:
    """Return no template on uncertainty; the caller runs its existing selector."""
    if not candidates or len(candidates) > 254:
        return NativeTemplateSelection()
    try:
        prompt = _ChoicePrompt.model_validate_json(
            load_meeting_prompt("meeting_jev_selection_prompt")
        )
    except MeetingPromptError, ValidationError:
        count_jev_outcome(JevUsage.MEETING_TEMPLATE, "prompt_unavailable")
        return NativeTemplateSelection()
    by_key = {f"c{index}": candidate for index, candidate in enumerate(candidates)}
    question = ChoiceQuestion(
        instructions=prompt.instructions,
        criteria={
            **{
                key: f"{item.category.value}: {item.name}. {item.description or ''}"
                for key, item in by_key.items()
            },
            "none": prompt.no_match,
        },
    )
    started = perf_counter()
    attempt = await choose_with_jev(
        usage=JevUsage.MEETING_TEMPLATE,
        user_id=user_id,
        run_id=run_id,
        state={"calendar_title": calendar_title, "transcript_excerpt": excerpt},
        question=question,
    )
    action: JevAction = "aborted"
    outcome, target = "selection_error", None
    try:
        if attempt.charge is not None:
            await record_selection_charge(meeting_id, user_id, run_id, attempt.charge)
        chosen, refused, outcome = _gated_candidate(attempt, by_key)
        unapplied = None if refused is None else _refused_candidate(attempt, refused)
        count_jev_outcome(JevUsage.MEETING_TEMPLATE, outcome)
        jev_decision_duration_seconds.labels(
            usage=JevUsage.MEETING_TEMPLATE, outcome=outcome
        ).observe(perf_counter() - started)
        action = "selected" if chosen else "fallback"
        target = f"{chosen.ref}: {chosen.name}" if chosen else "meeting_synthesis"
        return NativeTemplateSelection(chosen, attempt.charge, unapplied)
    except asyncio.CancelledError:
        action, outcome = "cancelled", "cancelled"
        raise
    finally:
        await record_action(
            user_id, attempt.diagnostic, action=action, outcome=outcome, target=target
        )

"""An atomic exclusion proposal; the existing HITL node still requires approval."""

import json
from collections.abc import Collection, Mapping
from typing import Any
from uuid import UUID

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
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.llm.typesafe_client import ChoiceQuestion

REFERENCE_SCOPE_KEY = "reference_scope"
# The list shape the HITL corpora measured: the items and the one scope question.
MAX_BATCH_QUESTIONS = 24
#: The two answers that decide an item; anything else decides nothing.
_ITEM_VERDICTS = frozenset({"keep", "exclude"})


def exclusion_questions(count: int) -> dict[str, ChoiceQuestion]:
    template = ChoiceQuestion.model_validate_json(
        load_prompt("jev_hitl_exclusion_question", version="v1")
    )
    return {
        **{f"item_{i}": template.filled(item_key=f"item_{i}") for i in range(count)},
        REFERENCE_SCOPE_KEY: ChoiceQuestion.model_validate_json(
            load_prompt("jev_hitl_reference_scope_question", version="v1")
        ),
    }


def _kept_indices(attempt: DecisionAttempt, count: int) -> list[int] | None:
    expected = {f"item_{i}" for i in range(count)} | {REFERENCE_SCOPE_KEY}
    if attempt.outcome != "success" or set(attempt.answers) != expected:
        return None
    scope = attempt.answers[REFERENCE_SCOPE_KEY]
    thresholds, usage = attempt.thresholds, JevUsage.HITL_EXCLUSION
    if scope.choice != "clear" or not gate_passes(
        thresholds, usage, "reference_scope", scope.confidence
    ):
        return None
    if any(
        not gate_passes(thresholds, usage, "item", attempt.answers[f"item_{i}"].confidence)
        or attempt.answers[f"item_{i}"].choice not in _ITEM_VERDICTS
        for i in range(count)
    ):
        return None
    return [i for i in range(count) if attempt.answers[f"item_{i}"].choice == "keep"]


def _unapplied_items(attempt: DecisionAttempt, count: int) -> dict[int, UnappliedAnswer]:
    """Each item's own answer, when the list was handed back to the existing filter.

    One hesitant item, or an unclear scope, sends the WHOLE list back: the items JEV
    answered clearly were not applied either, and each is compared at its own confidence.
    """
    if attempt.outcome != "success":
        return {}
    # The compared term: whether the item is kept.
    return {
        index: UnappliedAnswer(
            JevUsage.HITL_EXCLUSION, "item", answer.confidence, answer.choice == "keep"
        )
        for index in range(count)
        if (answer := attempt.answers.get(f"item_{index}")) is not None
        and answer.choice in _ITEM_VERDICTS
    }


def compare_with_filter(
    unapplied: Mapping[int, UnappliedAnswer], excluded: Collection[int] | None
) -> None:
    """File the existing filter's verdict on each item beside the answer JEV gave for it.

    Args:
        unapplied: Each item's unapplied answer, by its position in the list.
        excluded: The positions the existing filter excluded; ``None`` when its answer
            named no readable position — every item is then kept for the person to
            confirm, which is a safeguard and no verdict.
    """
    if excluded is None:
        return
    for index, answer in unapplied.items():
        compare_with_fallback(answer, index not in excluded)


async def try_filter_items(
    item_previews: list[dict[str, Any]],
    exclude_criteria: str,
    run_id: str | None,
) -> tuple[list[int] | None, dict[int, UnappliedAnswer]]:
    """Filter the proposed list natively, or hand it whole to the existing filter.

    Args:
        item_previews: The proposed items, as shown to the person.
        exclude_criteria: The person's words for what to exclude.
        run_id: The run the decision is billed to.

    Returns:
        The positions to keep, else ``None`` beside each item's unapplied answer by
        position — to hand to ``compare_with_filter`` — when JEV answered at all.
    """
    context = runtime_context_if_running()
    if context is None or not run_id or not 0 < len(item_previews) < MAX_BATCH_QUESTIONS:
        return None, {}
    # Snapshot the exact proposed list. Unsupported values, overflow or any
    # later mutation must not turn into a partial positional filter.
    try:
        snapshot = json.loads(json.dumps(item_previews, ensure_ascii=False, allow_nan=False))
    except ValueError, TypeError, RecursionError:
        return None, {}
    questions = exclusion_questions(len(snapshot))
    attempt = await choose_many_with_jev(
        usage=JevUsage.HITL_EXCLUSION,
        user_id=context.user_id,
        run_id=run_id,
        state={
            "exclude_criteria": exclude_criteria,
            "items": {f"item_{i}": item for i, item in enumerate(snapshot)},
        },
        questions=questions,
    )
    unchanged = item_previews == snapshot
    keep = _kept_indices(attempt, len(snapshot)) if unchanged else None
    await _record_result(context.user_id, attempt, snapshot, keep)
    if keep is not None or not unchanged:
        # Applied, or judged on a list that changed meanwhile: nothing to compare.
        return keep, {}
    return None, _unapplied_items(attempt, len(snapshot))


async def _record_result(
    user_id: UUID,
    attempt: DecisionAttempt,
    snapshot: list[dict[str, Any]],
    keep: list[int] | None,
) -> None:
    outcome = (
        "selected"
        if keep is not None
        else ("uncertain" if attempt.outcome == "success" else attempt.outcome)
    )
    await record_action(
        user_id,
        attempt.diagnostic,
        action="selected" if keep is not None else "fallback",
        outcome=outcome,
        target=(
            "item_filter"
            if keep is None
            else ("human_reconfirmation" if keep else "cancel_empty_selection")
        ),
        decision_labels=lambda: {
            **{
                f"item_{i}": str(item.get("subject") or item.get("title") or item.get("name") or i)
                for i, item in enumerate(snapshot)
            },
            REFERENCE_SCOPE_KEY: "Exclusion reference scope",
        },
    )
    count_jev_outcome(JevUsage.HITL_EXCLUSION, outcome)

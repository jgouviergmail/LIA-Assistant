"""Select an exact, fixed consultation after the normal authorized catalogue filter."""

from time import perf_counter
from typing import cast
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from pydantic import JsonValue

from src.core.constants import JEV_CONSULTATION_ANALYZER_CONFIDENCE_MIN
from src.core.context import get_request_tool_manifests
from src.core.run_config import run_id_of
from src.core.time_utils import now_utc
from src.domains.agents.analysis.query_intelligence import QueryIntelligence
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.registry.catalogue import get_tool_category, manifest_allows_mode
from src.domains.agents.services.planner.consultation_paths import (
    READ_PATHS,
    SELECTION_KEY,
    STEERING_KEY,
    ReadPath,
    consultation_question,
    steering_question,
)
from src.domains.agents.services.planner.planner_utils import build_plan_from_steps
from src.domains.agents.services.planner.planning_result import PlanningResult
from src.domains.agents.services.smart_catalogue_service import FilteredCatalogue
from src.domains.llm_config.jev_fallback_agreement import (
    UnappliedAnswer,
    compare_with_fallback,
)
from src.domains.llm_config.jev_gates import gate_passes, judged_absent
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.observability.metrics_jev import (
    jev_decision_duration_seconds,
)

# The fields the question reads. The analyzer's scores and reasoning are its own
# interpretation of the request, not evidence about it.
REQUEST_FIELDS = ("original_query", "english_query", "english_enriched_query")


def eligible_query(qi: QueryIntelligence, *, bounded: bool = False) -> bool:
    return (
        qi.immediate_intent == "search"
        and qi.confidence >= JEV_CONSULTATION_ANALYZER_CONFIDENCE_MIN
        and qi.immediate_confidence >= JEV_CONSULTATION_ANALYZER_CONFIDENCE_MIN
        and not qi.is_mutation_intent
        and len(qi.domains) == 1
        and qi.primary_domain in qi.domains
        and qi.turn_type == "ACTION"
        and (bounded or not qi.has_temporal_reference)
        and not _has_dependencies(qi)
        and bool(qi.english_query.strip())
    )


def _has_dependencies(qi: QueryIntelligence) -> bool:
    return bool(
        qi.resolved_context
        or qi.resolved_references
        or qi.for_each_detected
        or qi.has_cardinality_risk
        or qi.detected_skill_name
    )


def _accepted_path(
    attempt: DecisionAttempt,
    paths: dict[str, ReadPath],
    usage: JevUsage,
) -> ReadPath | None:
    """The listing both keys admit, or None: the planner keeps the turn.

    Two keys, both declared gates an administrator can move (``jev_gates``): the listing
    chosen with enough confidence, and the request judged NOT to dictate its own
    assessment. An answer that came back without either concludes nothing.
    """
    answer = attempt.answer
    steering = attempt.nouls.get(STEERING_KEY)
    if (
        attempt.outcome != "success"
        or answer is None
        or steering is None
        or not gate_passes(attempt.thresholds, usage, "path", answer.confidence)
        or not judged_absent(attempt.thresholds, usage, STEERING_KEY, steering.noul)
    ):
        return None
    return paths.get(answer.choice)


def _unserved_path(
    attempt: DecisionAttempt, paths: dict[str, ReadPath], usage: JevUsage
) -> UnappliedAnswer | None:
    """The listing JEV chose and the two keys did not serve: the planner decides instead.

    Read only for an attempt ``_accepted_path`` did not accept. An abstention (« other »)
    and a key that names no offered listing leave nothing to compare.
    """
    answer = attempt.answer
    path = paths.get(answer.choice) if answer is not None else None
    if attempt.outcome != "success" or answer is None or path is None:
        return None
    # The compared term: the tool the listing calls.
    return UnappliedAnswer(usage, "path", answer.confidence, path.tool)


def compare_with_plan(unapplied: UnappliedAnswer | None, result: PlanningResult) -> None:
    """File the tool the planner called alone beside the listing that was not served.

    What is compared is the TOOL, called alone: a plan of several steps, of none, or of
    another tool would not have been answered by the fixed listing. The parameters are
    not compared — one the planner adds may or may not narrow the listing — so an
    agreement here is a necessary condition, never a proof. A planning that produced no
    plan decided nothing and files nothing.

    Args:
        unapplied: The listing not served, or ``None`` when there is none to compare.
        result: What the planner answered for the same request.
    """
    if not result.success or result.plan is None:
        return
    steps = result.plan.steps
    compare_with_fallback(unapplied, steps[0].tool_name if len(steps) == 1 else None)


async def _record_outcome(
    owner: UUID,
    attempt: DecisionAttempt,
    selected: ReadPath | None,
    usage: JevUsage,
    started: float,
) -> None:
    outcome = (
        "selected"
        if selected
        else ("uncertain" if attempt.outcome == "success" else attempt.outcome)
    )
    await record_action(
        owner,
        attempt.diagnostic,
        action="selected" if selected else "fallback",
        outcome=outcome,
        target=selected.tool if selected else "planner",
    )
    count_jev_outcome(usage, outcome)
    jev_decision_duration_seconds.labels(usage=usage, outcome=outcome).observe(
        perf_counter() - started
    )


def available_paths(
    qi: QueryIntelligence,
    catalogue: FilteredCatalogue,
    candidates: dict[str, ReadPath] | None = None,
) -> dict[str, ReadPath]:
    filtered = set(catalogue.get_tool_names())
    allowed = {
        manifest.name: manifest
        for manifest in get_request_tool_manifests()
        if manifest.name in filtered
        and manifest_allows_mode(manifest, "pipeline")
        and not manifest.permissions.hitl_required
        and (
            manifest.mutation_policy == "read"
            or (manifest.mutation_policy is None and get_tool_category(manifest) == "search")
        )
    }
    return {
        key: value
        for key, value in (READ_PATHS if candidates is None else candidates).items()
        if value.domain == qi.primary_domain and value.tool in allowed
    }


async def try_consultation_plan(
    intelligence: QueryIntelligence,
    config: RunnableConfig,
    catalogue: FilteredCatalogue,
    *,
    journal_context: str,
) -> tuple[PlanningResult | None, UnappliedAnswer | None]:
    """Serve a fixed, authorized listing when both keys admit it; else keep the planner.

    Args:
        intelligence: The turn's analysis; only a plain single-domain read is eligible.
        config: The turn's config (run id, plan building).
        catalogue: The catalogue the turn may use, after every exclusion.
        journal_context: The turn's journal context, part of what the question reads.

    Returns:
        The one-step plan of the listing served, else ``None`` beside the listing the
        keys did not serve — to hand to ``compare_with_plan`` once the planner has
        answered — when JEV chose one.
    """
    context = runtime_context_if_running()
    from src.domains.agents.services.planner.jev_bounded_consultation import (
        bounded_paths,
        bounded_question,
        wants_bounded_path,
    )

    bounded = wants_bounded_path(intelligence)
    if context is None or not eligible_query(intelligence, bounded=bounded):
        return None, None
    anchor = now_utc()
    candidates = bounded_paths(intelligence, context.timezone, anchor) if bounded else None
    paths = available_paths(intelligence, catalogue, candidates)
    if not paths:
        return None, None
    question = bounded_question(paths) if bounded else consultation_question(paths)
    usage = JevUsage.CONSULTATION_BOUNDED if bounded else JevUsage.CONSULTATION_PATH
    request = intelligence.to_serializable_dict()
    started = perf_counter()
    attempt = await choose_many_with_jev(
        usage=usage,
        user_id=context.user_id,
        run_id=run_id_of(config, "unknown"),
        state=cast(
            JsonValue,
            {
                "intelligence": {key: request.get(key) for key in REQUEST_FIELDS},
                "journal_context": journal_context,
                "date_anchor": anchor.isoformat(),
                "timezone": context.timezone,
                "candidates": {
                    key: {"tool": value.tool, "parameters": dict(value.parameters)}
                    for key, value in paths.items()
                },
            },
        ),
        # Both keys in ONE request: the second is never a second call nor a second charge.
        questions={SELECTION_KEY: question, STEERING_KEY: steering_question()},
    )
    answer = attempt.answer
    selected = _accepted_path(attempt, paths, usage)
    await _record_outcome(context.user_id, attempt, selected, usage, started)
    if selected is None:
        return None, _unserved_path(attempt, paths, usage)
    # Reuse the same plan type and validators as generated plans. No execution or
    # approval is performed here; every parameter comes from a reviewed constant.
    from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType

    plan = build_plan_from_steps(
        [
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name=f"{selected.domain}_agent",
                tool_name=selected.tool,
                parameters=dict(selected.parameters),
                depends_on=[],
            )
        ],
        intelligence,
        config,
    )
    assert answer is not None
    plan.metadata["jev_path"] = answer.choice
    served = PlanningResult(
        plan=plan, success=True, used_template=True, filtered_catalogue=catalogue
    )
    return served, None

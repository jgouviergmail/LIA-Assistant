"""FOR_EACH HITL preparation — pre-execution, measured claims, previews.

Extracted verbatim from ``task_orchestrator_node`` (2026-08-17, file-size
ratchet): the cohesive unit that runs BEFORE a FOR_EACH bulk confirmation is
shown to the user. It pre-executes the provider steps once, measures the real
item counts, restates the scope claims with those counts (ADR-185: a count
shown is a claim — exact, or absent), extracts the item previews for the
"Informed HITL" card, and filters the pre-executed registry after an EDIT.

The orchestration itself (deciding WHEN to ask, persisting the context,
resuming after approval) stays in ``task_orchestrator_node`` — this module
only prepares what the confirmation shows and what execution resumes from.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any, NamedTuple

import structlog
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import CARDINALITY_ALL
from src.domains.agents.data_registry.models import RegistryItemType, generate_registry_id
from src.domains.agents.orchestration.for_each_utils import parse_for_each_reference
from src.domains.agents.orchestration.plan_schemas import for_each_parent_id
from src.domains.agents.semantic.plan_proof_scope import execution_evidence
from src.domains.agents.tools.runtime_helpers import extract_value_by_path
from src.domains.agents.utils.shape_agnostic import read_field
from src.infrastructure.observability.metrics_agents import (
    hitl_for_each_items_counted,
    hitl_for_each_pre_execution_duration,
    hitl_for_each_pre_execution_total,
)

if TYPE_CHECKING:
    from src.domains.agents.orchestration.plan_schemas import ExecutionPlan
    from src.domains.agents.services.hitl.scope_detector import ForEachScope

logger = structlog.get_logger(__name__)


def is_pre_approved_lot(
    drafts: list[dict[str, Any]],
    for_each_ctx: dict[str, Any] | None,
    *,
    plan_id: str,
    turn_id: Any,
) -> bool:
    """Whether these drafts may be confirmed as ONE lot (ADR-288).

    A lot is what the person already approved as a whole: every draft is an
    ITEM of a FOR_EACH step of the context they approved in this turn, and
    they all share one type. Anything else — two independent steps, a FOR_EACH
    nobody approved, a stranger among the members, two types — is reviewed one
    draft at a time.

    Args:
        drafts: The turn's draft critiques (``PendingDraftInfo`` dumps).
        for_each_ctx: The persisted FOR_EACH HITL context, if any.
        plan_id: The plan being executed.
        turn_id: The current turn.

    Returns:
        True only for a homogeneous, fully pre-approved lot of two or more.
    """
    approved_steps = _approved_for_each_steps(for_each_ctx, plan_id=plan_id, turn_id=turn_id)
    if len(drafts) < 2 or not approved_steps:
        return False
    if len({str(draft.get("draft_type", "")) for draft in drafts}) != 1:
        return False
    return all(for_each_parent_id(draft.get("step_id")) in approved_steps for draft in drafts)


def _approved_for_each_steps(
    for_each_ctx: dict[str, Any] | None, *, plan_id: str, turn_id: Any
) -> set[str]:
    """The FOR_EACH steps the person approved in THIS turn — none otherwise."""
    if not isinstance(for_each_ctx, dict) or not for_each_ctx.get("approved"):
        return set()
    if for_each_ctx.get("plan_id") != plan_id or for_each_ctx.get("turn_id") != turn_id:
        return set()
    return {
        str(step.get("step_id"))
        for step in for_each_ctx.get("steps") or []
        if isinstance(step, dict) and step.get("step_id")
    }


class ForEachPreExecution(NamedTuple):
    """What the FOR_EACH providers' own pass returned, and what it proved.

    Attributes:
        completed_steps: Step id → result, for ``execute_plan_parallel``.
        item_counts: ``for_each`` source → measured item count, for the question.
        registry: The registry items the providers produced.
        evidence: ``execution_evidence`` of the pass: the plan resumes from its
            results, so its clock reads their proofs too (ADR-335).
    """

    completed_steps: dict[str, dict[str, Any]]
    item_counts: dict[str, int]
    registry: dict[str, Any]
    evidence: dict[str, object] | None = None


async def pre_execute_for_each_providers(
    execution_plan: ExecutionPlan,
    for_each_steps: list[dict],
    config: RunnableConfig,
    run_id: str,
    initial_registry: dict[str, Any] | None = None,
    turn_id: int | None = None,
) -> ForEachPreExecution:
    """
    Pre-execute provider steps for FOR_EACH HITL to get accurate item counts.

    This function is called BEFORE HITL confirmation to:
    1. Identify provider steps (e.g., get_events in "$steps.get_events.events")
    2. Execute them (with their dependencies)
    3. Count actual items in results

    This ensures HITL shows the real number of items affected, not the schema
    default (for_each_max). For example, "Create a reminder for my next 2 meetings"
    will show "2 items" instead of "10 items".

    Args:
        execution_plan: The full ExecutionPlan
        for_each_steps: List of dicts with FOR_EACH step info (step_id, for_each_source)
        config: RunnableConfig with user context
        run_id: Run ID for logging
        initial_registry: Registry from state (for reference resolution)
        turn_id: Current turn ID for RegistryItem.meta injection

    Returns:
        The pass (``ForEachPreExecution``): the completed steps, the measured item
        counts, the registry items the providers produced and what the pass proved.

    Example:
        >>> for_each_steps = [{"step_id": "create_reminder", "for_each_source": "$steps.get_events.events"}]
        >>> completed_steps, item_counts, *_ = await pre_execute_for_each_providers(...)
        >>> # completed_steps = {"get_events": {"events": [...], "success": True}}
        >>> # item_counts = {"$steps.get_events.events": 2}
    """
    from src.domains.agents.orchestration.for_each_utils import (
        get_for_each_provider_step_id,
        items_walked,
    )
    from src.domains.agents.orchestration.pre_execution import (
        execute_steps_first,
        steps_needed_first,
    )

    pre_exec_start_time = time.time()

    # Identify unique provider step_ids
    provider_step_ids: set[str] = set()
    for_each_sources: dict[str, str] = {}  # step_id -> for_each_source

    for step_info in for_each_steps:
        for_each_source = step_info.get("for_each_source", "")
        provider_id = get_for_each_provider_step_id(for_each_source)
        if provider_id:
            provider_step_ids.add(provider_id)
            for_each_sources[step_info["step_id"]] = for_each_source

    if not provider_step_ids:
        logger.warning(
            "for_each_hitl_no_providers_found",
            run_id=run_id,
            for_each_steps=[s["step_id"] for s in for_each_steps],
        )
        hitl_for_each_pre_execution_total.labels(outcome="failure").inc()
        return ForEachPreExecution({}, {}, {})

    logger.info(
        "for_each_hitl_pre_executing_providers",
        run_id=run_id,
        provider_step_ids=list(provider_step_ids),
        for_each_sources=for_each_sources,
    )

    # The providers and every step they need, as a sub-plan of this plan.
    sub_plan_steps = steps_needed_first(execution_plan, provider_step_ids)
    if not sub_plan_steps:
        logger.warning(
            "for_each_hitl_no_steps_to_execute",
            run_id=run_id,
            provider_step_ids=list(provider_step_ids),
        )
        hitl_for_each_pre_execution_total.labels(outcome="failure").inc()
        return ForEachPreExecution({}, {}, {})

    logger.info(
        "for_each_hitl_sub_plan_created",
        run_id=run_id,
        sub_plan_steps=sub_plan_steps,
        original_plan_steps=len(execution_plan.steps),
    )

    # Execute sub-plan
    try:
        result = await execute_steps_first(
            execution_plan,
            provider_step_ids,
            config,
            run_id,
            initial_registry=initial_registry,
            turn_id=turn_id,
        )
        if result is None:
            raise RuntimeError("the pre-execution ran no step")
        completed_steps = result.completed_steps

        # Record success metric and duration
        pre_exec_duration = time.time() - pre_exec_start_time
        hitl_for_each_pre_execution_duration.observe(pre_exec_duration)
        hitl_for_each_pre_execution_total.labels(outcome="success").inc()

        logger.info(
            "for_each_hitl_pre_execution_completed",
            run_id=run_id,
            completed_step_ids=list(completed_steps.keys()),
            duration_seconds=round(pre_exec_duration, 3),
        )

    except Exception as e:
        # Record failure metric
        hitl_for_each_pre_execution_total.labels(outcome="failure").inc()

        logger.error(
            "for_each_hitl_pre_execution_failed",
            run_id=run_id,
            error=str(e),
            exc_info=True,
        )
        return ForEachPreExecution({}, {}, {})

    # Count the items each loop will walk, as the executor reads them.
    item_counts: dict[str, int] = {}

    for for_each_source in for_each_sources.values():
        if get_for_each_provider_step_id(for_each_source) not in completed_steps:
            continue

        count = len(items_walked(for_each_source, completed_steps) or [])
        item_counts[for_each_source] = count

        # Record items counted metric
        if count > 0:
            hitl_for_each_items_counted.observe(count)

    logger.info(
        "for_each_hitl_item_counts",
        run_id=run_id,
        item_counts=item_counts,
    )

    # BugFix 2026-01-24: Return the registry from pre-execution
    # This registry contains items from provider steps (e.g., events from get_events_tool)
    # Without this, when dependent steps fail (e.g., routes with null destinations),
    # the parent items are lost and not displayed
    pre_exec_registry = result.registry or {}

    return ForEachPreExecution(
        completed_steps, item_counts, pre_exec_registry, execution_evidence(result)
    )


def with_measured_caps(
    plan: ExecutionPlan,
    for_each_steps: list[dict[str, Any]],
    item_counts: dict[str, int],
    query_intelligence: object,
) -> ExecutionPlan:
    """The plan whose loops may handle every item the person is about to approve.

    A loop whose request gave no number carries the default cap: a net for a list nobody
    had counted. The question stated what the provider FOUND, the approved loop stopped at
    the net, and nothing said so. Once the list is measured, that cap gives way to the count,
    up to what a loop may hold. A number the request gave still bounds it, and any other cap
    is the plan's own reading of the request: it stays.

    Args:
        plan: The plan about to be confirmed, left as it is.
        for_each_steps: The steps to confirm; their ``for_each_max`` follows, in place.
        item_counts: Measured items per ``for_each`` source reference.
        query_intelligence: The turn's analysis, which knows the number the request gave.

    Returns:
        The plan, its raised caps included: the one that is confirmed, kept and run.
    """
    asked = read_field(query_intelligence, "cardinality_magnitude", CARDINALITY_ALL)
    bound = min(asked, settings.for_each_max_hard_limit)
    raised: dict[str, int] = {}
    for step in for_each_steps:
        found = item_counts.get(str(step.get("for_each_source")), 0)
        if step["for_each_max"] == settings.for_each_max_default < min(found, bound):
            step["for_each_max"] = raised[step["step_id"]] = min(found, bound)
    if not raised:
        return plan
    logger.info("for_each_caps_raised_to_measured", plan_id=plan.plan_id, caps=raised)
    steps = [
        step.model_copy(update={"for_each_max": raised.get(step.step_id, step.for_each_max)})
        for step in plan.steps
    ]
    return plan.model_copy(update={"steps": steps})


def _handled(step: dict[str, Any], found: int) -> int:
    """How many of the items found this step will handle: its cap bounds them."""
    return min(found, int(step.get("for_each_max") or found))


def _covered(for_each_steps: list[dict[str, Any]], source: str, found: int) -> int:
    """How many items of ONE list the steps will touch between them: its longest loop."""
    loops = [step for step in for_each_steps if str(step.get("for_each_source")) == source]
    return max((_handled(step, found) for step in loops), default=0)


def _measured_scope(step: dict[str, Any], item_counts: dict[str, int]) -> ForEachScope | None:
    """The approval rule read on what the step WILL do, or None when nothing measured it.

    A zero count measures nothing to approve: the orchestrator's « nothing to confirm »
    path handles it.
    """
    from src.domains.agents.services.hitl.scope_detector import detect_for_each_scope

    found = item_counts.get(str(step.get("for_each_source")))
    if not isinstance(found, int) or found <= 0:
        return None
    return detect_for_each_scope(
        iteration_count=_handled(step, found),
        tool_name=str(step.get("tool_name") or ""),
        is_mutation=False,  # Auto-detected from tool_name
    )


def refresh_for_each_scope_claims(
    for_each_steps: list[dict[str, Any]],
    item_counts: dict[str, int],
) -> None:
    """Restate each step's scope claims with the count it will really handle.

    The HITL decision is made BEFORE pre-execution, when only ``for_each_max``
    is known — so the reason baked into each step dict claimed the cap
    ("will execute 10 times" for a measured count of 1, prod 2026-08-17,
    request d4d2c6ed). Once the providers ran, the real counts exist, and the
    payload the user confirms says what the approved loop will do: the items
    found, within its cap (ADR-185: a count shown is a claim — exact, or absent).

    Deliberately touches CLAIMS only (reason, risk_level, is_mutation,
    ``item_count`` stamp): membership of the HITL list is decided again, on the
    same measured counts, by :func:`still_requiring_approval`.

    Args:
        for_each_steps: The step dicts persisted in the HITL context (mutated
            in place).
        item_counts: Measured items per ``for_each`` source reference, from
            :func:`pre_execute_for_each_providers`.
    """
    for step in for_each_steps:
        scope = _measured_scope(step, item_counts)
        if scope is None:
            # Nothing exact to claim: the step keeps what its cap said.
            continue
        step["item_count"] = scope.iteration_count
        step["is_mutation"] = scope.is_mutation
        step["risk_level"] = scope.risk_level.value
        step["reason"] = scope.reason


def still_requiring_approval(
    for_each_steps: list[dict[str, Any]],
    item_counts: dict[str, int],
) -> list[dict[str, Any]]:
    """The steps whose MEASURED count still requires the person's approval.

    Membership is decided before pre-execution, on the cap (``for_each_max``),
    the only number known then. Measured 2026-11-15 (ADR-390 qualification, E13):
    five tickets read one by one asked a « bulk operation » confirmation decided
    on a cap of ten, while the published rule asks a READ for approval only from
    ``for_each_warning_threshold`` items. Once the providers ran, the same rule
    (``detect_for_each_scope``) decides again on what the step will really handle. A
    step nothing measured keeps the decision its cap made, and so does a zero count,
    which the orchestrator's « nothing to confirm » path handles.

    Args:
        for_each_steps: The steps the cap put on the approval list.
        item_counts: Measured items per ``for_each`` source reference.

    Returns:
        The steps still to confirm, in their order.
    """
    kept: list[dict[str, Any]] = []
    for step in for_each_steps:
        scope = _measured_scope(step, item_counts)
        if scope is None or scope.requires_approval:
            kept.append(step)
    return kept


def affected_count(for_each_steps: list[dict[str, Any]], item_counts: dict[str, int]) -> int:
    """The items the approval question covers: those its steps will handle, or their caps.

    Args:
        for_each_steps: The steps still to confirm.
        item_counts: Measured items per ``for_each`` source reference.

    Returns:
        The items of each measured source that a step will handle, a list walked twice
        counted once; the steps' caps when none was measured; ``0`` when no step is left
        to confirm.
    """
    sources = {str(step.get("for_each_source")) for step in for_each_steps}
    measured = [
        _covered(for_each_steps, source, found)
        for source, found in item_counts.items()
        if source in sources
    ]
    if measured:
        return sum(measured)
    return sum(int(step.get("for_each_max") or 0) for step in for_each_steps)


def confirmed_hitl_steps(
    ctx: dict[str, Any], for_each_steps: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """On a resumed approval, the plan's list narrowed to the steps the person confirmed.

    The resume rebuilds the list from the caps, while the context persisted the
    steps the MEASURED counts left to confirm (:func:`still_requiring_approval`);
    the approved selection is checked against the steps it was given for.

    Args:
        ctx: The persisted FOR_EACH approval context.
        for_each_steps: The list the plan's caps put on the approval list.

    Returns:
        Those of the steps the context names, in the plan's order.
    """
    confirmed = {step.get("step_id") for step in ctx.get("steps") or []}
    return [step for step in for_each_steps if step.get("step_id") in confirmed]


def _append_preview_index(indices: list[int] | None, index: int) -> None:
    if indices is not None:
        indices.append(index)


def _objects_that_hold(beside: dict[str, Any], reference: str) -> tuple[str, list[dict[str, Any]]]:
    """The first list of a result whose objects carry a reference, and those objects.

    Args:
        beside: The result, or the part of it the loop's list stands in.
        reference: The field an object holds the reference in (``document_id``).

    Returns:
        The key of that list and its objects; an empty key and no object without one.
    """
    for listed, rows in beside.items():
        if not isinstance(rows, list):
            continue
        if objects := [row for row in rows if isinstance(row, dict) and reference in row]:
            return listed, objects
    return "", []


def _as_their_result_names_them(
    result: dict[str, Any], field_path: str, items: list[Any]
) -> tuple[str, list[Any]]:
    """The items of a loop, a reference replaced by the object its own step gives of it.

    A listing publishes ``document_ids`` beside ``documents``: the one object whose
    ``document_id`` is the reference says what it names. A reference no object holds,
    or that two hold, stays itself: the question counts it and names nothing by
    guesswork.

    Args:
        result: The step's result.
        field_path: Where the loop's list is in it.
        items: That list.

    Returns:
        The key of the list that names them and the items, in their order; the path
        and the items as they are when no list beside theirs does.
    """
    parent_path, _, key = field_path.rpartition(".")
    beside = extract_value_by_path(result, parent_path) if parent_path else result
    if not isinstance(beside, dict) or any(isinstance(item, dict) for item in items):
        return field_path, items
    reference = key.removesuffix("s")
    listed, objects = _objects_that_hold(beside, reference)
    if not objects:
        return field_path, items
    named = [[held for held in objects if held[reference] == item] for item in items]
    return listed, [
        held[0] if len(held) == 1 else item for item, held in zip(items, named, strict=True)
    ]


def extract_item_previews_for_hitl(
    pre_exec_registry: dict[str, Any],
    for_each_steps: list[dict],
    completed_steps: dict[str, dict[str, Any]],
    *,
    original_indices: list[int] | None = None,
) -> list[dict[str, Any]]:
    """
    Extract item previews from pre-executed registry for FOR_EACH HITL display.

    This function provides "Informed HITL" - showing users exactly what items
    will be affected before they confirm a bulk operation.

    Args:
        pre_exec_registry: Registry items from pre-execution (RegistryItem objects)
        for_each_steps: List of for_each step info dicts
        completed_steps: Completed step results with actual data

    Returns:
        List of preview dicts with key fields per domain type

    Example output:
        [
            {"subject": "Meeting tomorrow", "from": "john@example.com"},
            {"subject": "Project update", "from": "jane@example.com"},
        ]
    """
    from src.core.constants import FOR_EACH_PREVIEW_FIELDS

    previews: list[dict[str, Any]] = []

    # Get the for_each source to identify which items to preview
    if not for_each_steps:
        return previews

    # Use first for_each step's source to find items
    for_each_source = for_each_steps[0].get("for_each_source", "")
    provider_id, field_path = parse_for_each_reference(for_each_source)

    if not provider_id or not field_path or provider_id not in completed_steps:
        return previews

    # Get items from completed step (reuse centralized utility - DRY)
    result_data = completed_steps[provider_id]
    items = extract_value_by_path(result_data, field_path)

    if not items or not isinstance(items, list):
        return previews

    listed, items = _as_their_result_names_them(result_data, field_path, items)

    # Detect domain from registry items or field path
    domain = detect_domain_from_items(pre_exec_registry, listed)

    # Get preview fields for this domain
    preview_fields = FOR_EACH_PREVIEW_FIELDS.get(domain, [])

    # Every item the loops over this list will handle, and none they will leave out.
    shown = _covered(for_each_steps, for_each_source, len(items))
    for original_index, item in enumerate(items[:shown]):
        if not isinstance(item, dict):
            continue

        preview: dict[str, Any] = {}
        for field_path_tuple in preview_fields:
            primary_path, fallback_path = field_path_tuple
            value = extract_value_by_path(item, primary_path)
            if value is None and fallback_path:
                value = extract_value_by_path(item, fallback_path)
            if value is not None:
                # Use last part of path as key (e.g., "names.0.displayName" -> "displayName")
                key = primary_path.split(".")[-1]
                preview[key] = value

        if preview:
            previews.append(preview)
            _append_preview_index(original_indices, original_index)

    logger.debug(
        "item_previews_extracted",
        domain=domain,
        preview_count=len(previews),
        total_items=len(items),
    )

    return previews


def detect_domain_from_items(
    pre_exec_registry: dict[str, Any],
    field_path: str,
) -> str:
    """Detect canonical domain name from registry items or field path.

    Returns the singular domain name (e.g., "email", "event", "reminder")
    for use with FOR_EACH_PREVIEW_FIELDS. Registry meta.domain stores the
    result_key (plural, e.g., "emails", "reminders"), so we normalize it
    via get_domain_from_result_key().

    Args:
        pre_exec_registry: Registry with RegistryItem objects
        field_path: Field path like "emails", "events", "contacts"

    Returns:
        Canonical domain string (e.g., "email", "event", "contact")
    """
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
    from src.domains.agents.utils.type_domain_mapping import get_domain_from_result_key

    # Try to get domain from registry items (meta.domain is result_key, normalize)
    for item in pre_exec_registry.values():
        if hasattr(item, "meta") and hasattr(item.meta, "domain"):
            meta_domain = item.meta.domain
            # Normalize: meta.domain is result_key (plural) → canonical domain (singular)
            canonical = get_domain_from_result_key(meta_domain)
            if canonical:
                return canonical
            # If mapping doesn't know it, use as-is (unknown domain)
            return meta_domain

    # Fallback: use centralized mapping from field path (DRY), then the result key
    # of a domain whose items are no registry item (the documents of a space).
    declared = (name for name, known in DOMAIN_REGISTRY.items() if known.result_key == field_path)
    return get_domain_from_result_key(field_path) or next(declared, "unknown")


def filter_registry_by_items(
    pre_exec_registry: dict[str, Any],
    filtered_items: list[dict[str, Any]],
    field_path: str,
    run_id: str,
) -> dict[str, Any]:
    """
    Filter pre_exec_registry to keep only items matching filtered_items.

    After FOR_EACH HITL filtering, pre_executed_steps contains filtered items
    but pre_exec_registry still has all original items. This causes response_node
    to see the full list and generate incorrect responses.

    This function:
    1. Gets registry config from centralized mapping (type_domain_mapping)
    2. Extracts unique keys from filtered_items
    3. Regenerates expected registry IDs
    4. Filters pre_exec_registry to keep only matching items

    Args:
        pre_exec_registry: Registry dict with RegistryItem objects (keyed by registry_id)
        filtered_items: List of items to KEEP (from pre_executed_steps after filtering)
        field_path: Field path like "emails", "events", "contacts"
        run_id: For logging

    Returns:
        Filtered registry dict containing only items matching filtered_items
    """
    from src.domains.agents.utils.type_domain_mapping import (
        ITEMS_KEY_TO_REGISTRY_CONFIG,
        get_registry_config_for_items_key,
        is_items_key_for_each_filterable,
    )

    if not pre_exec_registry or not filtered_items:
        return pre_exec_registry

    # Get domain config from centralized mapping (DRY)
    config = get_registry_config_for_items_key(field_path)
    if not config:
        logger.warning(
            "filter_registry_unknown_domain",
            run_id=run_id,
            field_path=field_path,
            available_domains=list(ITEMS_KEY_TO_REGISTRY_CONFIG.keys()),
        )
        return pre_exec_registry

    # Composite-ID domains (routes/locations/weathers) cannot have their registry
    # ID regenerated from one payload field. Attempting it empties the registry
    # or raises — see FOR_EACH_UNFILTERABLE_ITEMS_KEYS. Keep the registry whole:
    # the response may then mention one item too many, whereas an empty registry
    # strips every card and an exception abandons the confirmed plan entirely.
    if not is_items_key_for_each_filterable(field_path):
        logger.warning(
            "filter_registry_composite_id_domain",
            run_id=run_id,
            field_path=field_path,
            registry_size=len(pre_exec_registry),
        )
        return pre_exec_registry

    registry_type_name, unique_key_field = config

    # Convert type name to RegistryItemType enum
    item_type = RegistryItemType(registry_type_name)

    # Extract unique keys from filtered items and generate expected registry IDs.
    # Only a string key can regenerate an ID; anything else is a mapping/payload
    # mismatch, and crashing here would abandon a plan the user already approved.
    expected_ids: set[str] = set()
    for item in filtered_items:
        unique_key = item.get(unique_key_field)
        if isinstance(unique_key, str) and unique_key:
            registry_id = generate_registry_id(item_type, unique_key)
            expected_ids.add(registry_id)

    if not expected_ids:
        logger.warning(
            "filter_registry_no_unique_keys",
            run_id=run_id,
            field_path=field_path,
            unique_key_field=unique_key_field,
            item_count=len(filtered_items),
        )
        return pre_exec_registry

    # Filter registry to keep only expected items
    filtered_registry = {
        registry_id: item
        for registry_id, item in pre_exec_registry.items()
        if registry_id in expected_ids
    }

    logger.info(
        "registry_filtered_after_for_each",
        run_id=run_id,
        field_path=field_path,
        original_count=len(pre_exec_registry),
        filtered_count=len(filtered_registry),
        expected_ids_count=len(expected_ids),
    )

    return filtered_registry

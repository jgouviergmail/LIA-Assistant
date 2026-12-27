"""The FOR_EACH rules: when a plan must iterate, and over what.

Extracted from ``semantic_validator`` (file-size ratchet). A plan that iterates is asked
whether its cap covers the number the person gave, whether its loop names a step of the
plan, whether its parameters read the item. A plan that does not is asked whether the
person said « each », and whether several of its calls are one iteration written by hand.

The rules are deterministic: they read the plan, what its tools declare and the
analysis's verdict, never a model. Each demands only what a plan can hold (ADR-184): a cap
the schema accepts, a collection a step produces. The planner reads the corrections on
replan, so their words are prompt text (``semantic_validator_lines``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from src.core.config import settings
from src.core.constants import CARDINALITY_ALL, FOR_EACH_ITEM_REF, TOOL_NAME_DELEGATE_SUB_AGENT
from src.domains.agents.utils.shape_agnostic import read_field
from src.infrastructure.observability.logging import get_logger

from .for_each_utils import parse_for_each_reference
from .plan_predicates import (
    UNDECLARED_COLLECTION,
    iterable_collections_of,
    iterable_collections_of_step,
    whole_collection_read,
)
from .reference_strings import parameter_strings
from .validation_models import SemanticIssueType
from .validator_lines import validator_lines

if TYPE_CHECKING:
    from .plan_schemas import ExecutionPlan, ExecutionStep

logger = get_logger(__name__)

#: What a broken rule answers: the correction for the planner, and its type.
_Refusal = tuple[str, SemanticIssueType]

#: One item read by its position in what a step returns (``$steps.step_1.events[2].where``,
#: a template's ``steps.step_1.events[2]``): the step, the collection, the position.
_ITEM_BY_INDEX = re.compile(r"steps\.(\w+)\.([\w.]+)\[(\d+)\]")


def validate_for_each_patterns(
    plan: ExecutionPlan,
    query_intelligence: Any | None = None,
) -> tuple[bool, str | None, SemanticIssueType | None]:
    """Judge a plan's iterations: the ones it holds, or the one it owes.

    Args:
        plan: ExecutionPlan to validate.
        query_intelligence: The analysis, as an object or a mapping: « each » detected, the
            collection it named, how many items it expects.

    Returns:
        Tuple of (is_valid, error_feedback, issue_type):
            - is_valid: True if for_each patterns are valid
            - error_feedback: Correction instruction if invalid, None if valid
            - issue_type: SemanticIssueType if invalid, None if valid
    """
    collection_key: str | None = read_field(query_intelligence, "for_each_collection_key")
    expected: int | None = read_field(query_intelligence, "cardinality_magnitude")
    loops = [step for step in plan.steps if step.for_each is not None]

    refusal: _Refusal | None
    if loops:
        refusal = _capped_too_low(loops, expected) or _source_missing(plan, loops)
        refusal = refusal or _item_unread(loops)
    else:
        each = read_field(query_intelligence, "for_each_detected", False)
        refusal = _owed_for_each(plan, collection_key, expected) if each else None
        refusal = refusal or _written_by_hand(plan)

    if refusal is None:
        return True, None, None
    feedback, issue_type = refusal
    return False, feedback, issue_type


def _capped_too_low(loops: Sequence[ExecutionStep], expected: int | None) -> _Refusal | None:
    """A loop whose cap is under the number of items the person gave.

    « All of them » gives no number, and no plan may write a cap above the schema's: the
    most that is demanded is the most a loop may hold.

    Args:
        loops: The steps of the plan that iterate.
        expected: How many items the analysis expects; None when it cannot say.

    Returns:
        The refusal of the first loop capped too low, or None.
    """
    if expected is None or expected == CARDINALITY_ALL:
        return None
    wanted = min(expected, settings.for_each_max_hard_limit)
    for loop in loops:
        if loop.for_each_max < wanted:
            feedback = validator_lines()["for_each_cap_low"].format(
                step=loop.step_id, cap=loop.for_each_max, count=expected, wanted=wanted
            )
            return feedback, SemanticIssueType.FOR_EACH_MAX_EXCEEDED
    return None


def _source_missing(plan: ExecutionPlan, loops: Sequence[ExecutionStep]) -> _Refusal | None:
    """A loop that can never run: no OTHER step of the plan returns what it names.

    An unknown step, the loop itself, a step with no collection named, no reference at all.
    A step written after the loop is a source like another: the executor waits for it.

    Args:
        plan: The plan the loops belong to.
        loops: The steps of the plan that iterate.

    Returns:
        The refusal, naming what the other steps of the plan produce, or None.
    """
    for loop in loops:
        others = [step for step in plan.steps if step.step_id != loop.step_id]
        source, _path = parse_for_each_reference(loop.for_each or "")
        if any(step.step_id == source for step in others):
            continue
        produced = [
            reference for step in others for reference in iterable_collections_of_step(step)
        ]
        lines = validator_lines()
        feedback = lines["for_each_source_missing"].format(
            step=loop.step_id,
            source=loop.for_each,
            collections=", ".join(produced) or lines["for_each_no_collection"],
        )
        return feedback, SemanticIssueType.FOR_EACH_INVALID_REFERENCE
    return None


def _item_unread(loops: Sequence[ExecutionStep]) -> _Refusal | None:
    """A loop whose parameters read one fixed item of its collection, never ``$item``.

    Every turn of it would do the same thing with the same item. A loop that reads
    ``$item`` may also read a fixed one (« from the first place to each of the others »).

    Args:
        loops: The steps of the plan that iterate.

    Returns:
        The refusal of the first such loop, or None.
    """
    for loop in loops:
        source, path = parse_for_each_reference(loop.for_each or "")
        texts = [text for _where, text in parameter_strings(loop.parameters)]
        if source is None or any(FOR_EACH_ITEM_REF in text for text in texts):
            continue
        collection = f"$steps.{source}.{path}"
        # Whatever stands between the brackets: [0], but also [INDEX], [i], [*].
        fixed = re.compile(re.escape(collection) + r"\[[^\]]+\]")
        found = next((match for text in texts if (match := fixed.search(text))), None)
        if found is not None:
            feedback = validator_lines()["for_each_item_unread"].format(
                step=loop.step_id, source=collection, found=found.group(0)
            )
            return feedback, SemanticIssueType.FOR_EACH_MISSING_ITEM_REF
    return None


def _owed_for_each(
    plan: ExecutionPlan, collection_key: str | None, expected: int | None
) -> _Refusal | None:
    """What to tell the planner when a request about « each » is owed a ``for_each``.

    Three plans cover each item without one, and are owed nothing:

    - several explicit delegations, each to a different expert;
    - a plan no step of which produces a collection: nothing to iterate OVER, so the
      demand asks the planner for ``$steps.step_N.<collection>`` when no step declares
      one. No plan can satisfy it and the verdict never converges (dev 2026-08-02: « the
      3 first results » read as « for EACH browsers », 16 planning cycles and a
      clarification the person could not escape, since their answer cannot change what
      the ANALYSIS decided about the original message). Deliberately narrow: it takes
      PROOF that no collection exists, so a missing ``for_each`` over ``contacts[]`` is
      still caught;
    - a plan that acts on no record and hands a collection WHOLE to a read
      (``plan_predicates.whole_collection_read``).

    Args:
        plan: The plan, which holds no ``for_each`` step.
        collection_key: The collection the analysis believed should be iterated.
        expected: How many items the analysis expects, for the log.

    Returns:
        The refusal, or None when the plan owes no ``for_each``.
    """
    delegate_steps = [s for s in plan.steps if s.tool_name == TOOL_NAME_DELEGATE_SUB_AGENT]
    if len(delegate_steps) >= 2:
        logger.info(
            "for_each_satisfied_by_explicit_sub_agent_delegation",
            delegate_step_count=len(delegate_steps),
            for_each_collection_key=collection_key,
            cardinality_magnitude=expected,
        )
        return None
    produced = iterable_collections_of(plan)
    if not produced:
        _count_for_each_demand_dropped(collection_key, plan)
        return None
    if whole_collection_read(plan):
        logger.info(
            "for_each_satisfied_by_whole_collection_read",
            for_each_collection_key=collection_key,
            tools=[step.tool_name for step in plan.steps],
        )
        return None
    # The suggested reference names a collection the plan REALLY produces
    # (manifest-backed), never the context key the analyzer guessed: `web_searchs` IS a
    # declared context type, but the tool returns `results` — pointing at the former
    # sends the planner after a reference that can never resolve (ADR-184: what a
    # validator demands, its producer must be able to produce).
    lines = validator_lines()
    feedback = lines["for_each_owed"].format(
        collection=collection_key or lines["for_each_any_item"],
        reference=produced[0],
        collections=", ".join(produced),
    )
    return feedback, SemanticIssueType.FOR_EACH_MISSING_CARDINALITY


def _count_for_each_demand_dropped(collection_key: str | None, plan: ExecutionPlan) -> None:
    """Record a for_each requirement dropped for lack of an iterable source.

    A rising rate points at the ANALYZER over-detecting cardinality; this only
    stops that over-detection from blocking a plan nobody could fix.

    Args:
        collection_key: The collection the analyzer believed should be iterated.
        plan: The plan whose tools produce no collection at all.
    """
    from src.infrastructure.observability.metrics_agents import (
        semantic_validation_for_each_demand_dropped,
    )

    logger.info(
        "for_each_demand_dropped_no_iterable_source",
        for_each_collection_key=collection_key,
        tools=[step.tool_name for step in plan.steps],
    )
    semantic_validation_for_each_demand_dropped.inc()


def _written_by_hand(plan: ExecutionPlan) -> _Refusal | None:
    """Several calls of one tool that are one iteration, written out call by call.

    The planner reads three meetings by their positions instead of iterating: it guessed
    how many there are, and what lies past its guess is silently left out. Explicit
    delegations are exempt: each goes to a different expert.

    Args:
        plan: The plan, which holds no ``for_each`` step.

    Returns:
        The refusal of the first such group of calls, or None.
    """
    calls: dict[str, list[ExecutionStep]] = {}
    for step in plan.steps:
        if step.tool_name and step.tool_name != TOOL_NAME_DELEGATE_SUB_AGENT:
            calls.setdefault(step.tool_name, []).append(step)

    for tool_name, copies in calls.items():
        parent = _only_parent(plan, copies) if len(copies) > 1 else None
        reference = _collection_walked(parent, copies) if parent is not None else None
        if parent is None or reference is None:
            continue
        logger.info(
            "structural_for_each_pattern_detected",
            repeated_tool=tool_name,
            count=len(copies),
            parent_step_id=parent.step_id,
            parent_tool=parent.tool_name,
        )
        feedback = validator_lines()["for_each_copies"].format(
            count=len(copies),
            tool=tool_name,
            steps=", ".join(step.step_id for step in copies),
            parent=parent.step_id,
            reference=reference,
        )
        return feedback, SemanticIssueType.CARDINALITY_MISMATCH
    return None


def _only_parent(plan: ExecutionPlan, copies: Sequence[ExecutionStep]) -> ExecutionStep | None:
    """The one step every copy depends on, and nothing else, or None.

    Compared copy by copy: one that depends on nothing is a read of its own — reading
    again after an act is not an iteration (spec 2026-10-29 D7).

    Args:
        plan: The plan the copies belong to.
        copies: The steps calling one same tool.

    Returns:
        The parent step, or None when the copies do not share a single one.
    """
    feeds = {frozenset(step.depends_on) for step in copies}
    if len(feeds) != 1 or len(feed := next(iter(feeds))) != 1:
        return None
    (parent_id,) = feed
    return next((step for step in plan.steps if step.step_id == parent_id), None)


def _collection_walked(parent: ExecutionStep, copies: Sequence[ExecutionStep]) -> str | None:
    """The collection of ``parent`` the copies walk, as a ``for_each`` can name it.

    Copies walk a collection when each reads ONE item of it, not all the same one, or when
    they are one call written several times. Calls that read the same item, or none, and
    differ elsewhere are as many requests: the PDF and the spreadsheet of one dataset.

    Args:
        parent: The step every copy depends on.
        copies: The steps calling one same tool.

    Returns:
        The reference, or None when the copies are no iteration, or when the parent's tool
        declares that it returns no collection: there would be nothing to iterate over.
    """
    declared = iterable_collections_of_step(parent)
    if not declared:
        return None
    path = _read_by_position(parent.step_id, copies)
    if path is None:
        one_call = all(step.parameters == copies[0].parameters for step in copies)
        return declared[0] if one_call else None
    walked = f"$steps.{parent.step_id}.{path}"
    undeclared = declared[0].endswith(UNDECLARED_COLLECTION)
    return walked if undeclared or walked in declared else declared[0]


def _read_by_position(parent_id: str, copies: Sequence[ExecutionStep]) -> str | None:
    """The one collection of a step of which each copy reads one item, by its position.

    Args:
        parent_id: The step whose collections are looked for.
        copies: The steps calling one same tool.

    Returns:
        The collection's path, or None when a copy reads none of it or several items, when
        they read several collections, or all the same item.
    """
    reads = [
        {
            (path, position)
            for _where, text in parameter_strings(step.parameters)
            for step_id, path, position in _ITEM_BY_INDEX.findall(text)
            if step_id == parent_id
        }
        for step in copies
    ]
    if any(len(read) != 1 for read in reads):
        return None
    items = set().union(*reads)
    paths = {path for path, _position in items}
    return next(iter(paths)) if len(items) > 1 and len(paths) == 1 else None

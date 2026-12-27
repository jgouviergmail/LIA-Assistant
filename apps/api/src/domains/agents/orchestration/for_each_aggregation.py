"""The entry a FOR_EACH writes under its own step id once its items have run.

After expansion, ``step_2`` runs as ``step_2_item_0``, ``step_2_item_1``…, yet
later steps still reference ``$steps.step_2.places`` and the plan's mapper only
reads the plan's own steps. The aggregate written under ``step_2`` serves both.

It is built from the items that SUCCEEDED (ADR-347). It used to merge every
item, so the only ``success`` value it met was a failed item's ``False``: one
failure out of three made the whole aggregate a failure, the mapper dropped it,
and the response lost every confirmation and every result of the loop. A
partial failure is now a success carrying its failed items
(``FIELD_FOR_EACH_FAILED_ITEMS``) — the field states the partial, never the
status (ADR-303) — and only a loop whose every item failed is a failure.

It also carries what the loop LEFT of its list (``FIELD_FOR_EACH_LEFT_OUT``, 2026-12-25):
the items it never ran have no entry of their own, so ten mails out of twenty-five were
told as « your mails ». The turn's honesty block says it (:func:`loops_left_short`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypedDict

import structlog

from src.core.field_names import (
    FIELD_ERROR,
    FIELD_ERROR_CODE,
    FIELD_FOR_EACH_AGGREGATE,
    FIELD_FOR_EACH_FAILED_ITEMS,
    FIELD_FOR_EACH_LEFT_OUT,
    FIELD_PARTIAL,
    FIELD_RESULT,
    FIELD_STEP_ID,
    FIELD_STEP_WORDS,
    FIELD_SUCCESS,
)
from src.core.tool_outcome import declared_completeness
from src.domains.agents.orchestration.held_steps import ONE_PER_TURN
from src.domains.agents.utils.shape_agnostic import read_field

logger = structlog.get_logger(__name__)

#: Why a loop left items of its list: it holds more of them than the loop handles in a turn,
#: one failed and this loop goes no further, or an item asked the person while it holds the
#: one resource they need.
LIMIT, STOPPED = "limit", "stopped"
_REASONS = (LIMIT, STOPPED, ONE_PER_TURN)


class LeftOut(TypedDict):
    """What a loop left of its list, as its aggregate carries it."""

    found: int
    left: int
    reason: str


#: The keys a loop keeps one value of per item: a step's words, and its result (the
#: words of a tool without a result of its own, or the tool's own answer).
_ONE_PER_ITEM = frozenset({FIELD_RESULT, FIELD_STEP_WORDS})


def aggregate_for_each_results(
    completed_steps: dict[str, dict[str, object]],
    original_step_id: str,
    expanded_step_ids: list[str],
    left_out: LeftOut | None = None,
) -> None:
    """Write the aggregate of a FOR_EACH's items under its original step id.

    Example::

        completed_steps["step_2_item_0"] = {"places": [a, b]}
        completed_steps["step_2_item_1"] = {"success": False, "error": "…"}
        completed_steps["step_2_item_2"] = {"places": [c]}
        # becomes, under "step_2":
        {"places": [a, b, c], FIELD_FOR_EACH_FAILED_ITEMS: [{"step_id":
         "step_2_item_1", "error": "…", "error_code": None}],
         FIELD_FOR_EACH_AGGREGATE: True}

    Args:
        completed_steps: Results of the completed steps, modified in place.
        original_step_id: The FOR_EACH step's id (e.g. ``"step_2"``).
        expanded_step_ids: Its items' ids, in item order.
        left_out: What it left of its list. None when it left nothing, and when its items
            are aggregated again: what the first aggregate said of the list still holds.
    """
    if not expanded_step_ids:
        logger.debug("for_each_aggregation_skipped_empty", original_step_id=original_step_id)
        return
    items = [
        (item_id, completed_steps[item_id])
        for item_id in expanded_step_ids
        if item_id in completed_steps
    ]
    if not items:
        logger.warning(
            "for_each_aggregation_no_results",
            original_step_id=original_step_id,
            expanded_step_ids=expanded_step_ids,
        )
        return
    failed = [(item_id, result) for item_id, result in items if result.get(FIELD_SUCCESS) is False]
    succeeded = [result for _, result in items if result.get(FIELD_SUCCESS) is not False]

    aggregated = _merge_item_results(succeeded) if succeeded else _all_failed(failed[0][1])
    if failed:
        aggregated[FIELD_FOR_EACH_FAILED_ITEMS] = [
            _failed_item(item_id, result) for item_id, result in failed
        ]
    aggregated.update(
        _part_of_the_whole(succeeded, left_out or _left_of(completed_steps.get(original_step_id)))
    )
    # The readers that list failures skip the aggregate by this marker: its
    # items are listed one by one, and an all-failed aggregate is not one more.
    aggregated[FIELD_FOR_EACH_AGGREGATE] = True
    completed_steps[original_step_id] = aggregated

    logger.info(
        "for_each_results_aggregated",
        original_step_id=original_step_id,
        expanded_count=len(expanded_step_ids),
        succeeded_count=len(succeeded),
        failed_count=len(failed),
        aggregated_keys=list(aggregated.keys()),
    )


def loops_left_short(completed_steps: object, query_intelligence: object) -> dict[str, LeftOut]:
    """The loops that left items of their list the person has to be told of.

    A loop that handled the very number the request gave left nothing out: « my next two
    meetings » says nothing of the others. The very number, never « at least »: it may count
    another list (« a mail to each guest of my next meeting »).

    Args:
        completed_steps: The results of a plan's steps, by step id, as the run or the state
            holds them.
        query_intelligence: The request's analysis, which carries the number it gave.

    Returns:
        What each of those loops left, by step id; empty when none did.
    """
    if not isinstance(completed_steps, Mapping):
        return {}
    asked = read_field(query_intelligence, "cardinality_magnitude")
    short: dict[str, LeftOut] = {}
    for step_id, result in completed_steps.items():
        left_out = _left_of(result)
        if left_out is None:
            continue
        if left_out["reason"] == LIMIT and asked == left_out["found"] - left_out["left"]:
            continue
        short[step_id] = left_out
    return short


def _left_of(result: object) -> LeftOut | None:
    """What a step's result says its loop left, or None.

    The data of a tool, a third party's included, lies under its step's id and may hold this
    very key, while what is read here reaches the model outside any quotes: two numbers and
    a reason of ours, or nothing.

    Args:
        result: The entry of a step, whatever its shape.

    Returns:
        What the loop left, None when the entry says nothing of the kind.
    """
    said = read_field(result, FIELD_FOR_EACH_LEFT_OUT)
    if not isinstance(said, Mapping):
        return None
    found, left, reason = said.get("found"), said.get("left"), said.get("reason")
    if not isinstance(found, int) or not isinstance(left, int) or reason not in _REASONS:
        return None
    return LeftOut(found=found, left=left, reason=reason)


def _part_of_the_whole(
    succeeded: list[dict[str, object]], left_out: LeftOut | None
) -> dict[str, object]:
    """What an aggregate says when its successful items are not the whole of the list.

    Args:
        succeeded: The successful items' entries.
        left_out: What the loop left of its list.

    Returns:
        The marks to add, none when the loop read everything.
    """
    said: dict[str, object] = {}
    if any(declared_completeness(result) is False for result in succeeded):
        # A scalar keeps the last item's value: the last one read whole said it of them all.
        said[FIELD_PARTIAL] = True
    if left_out is not None:
        said[FIELD_FOR_EACH_LEFT_OUT] = left_out
    return said


def _merge_item_results(results: list[dict[str, object]]) -> dict[str, object]:
    """Merge successful items: lists concatenated, one per item kept, else the last.

    A key whose every value is a list concatenates them. ``result`` and a step's
    words (``FIELD_STEP_WORDS``) keep one value per item (a list when there are
    several — one reminder per item must reach the answer, not only the last one;
    one answer per item stays one per item, ADR-074 amendment 2026-12-12). Any
    other key keeps its last non-None value.

    Args:
        results: The successful items' entries, in item order.

    Returns:
        The merged entry.
    """
    merged: dict[str, object] = {}
    for key in dict.fromkeys(key for result in results for key in result):
        value = _merged_value(key, [result[key] for result in results if key in result])
        if value is not None:
            merged[key] = value
    return merged


def _merged_value(key: str, values: list[object]) -> object:
    """One key's merged value across the successful items (see ``_merge_item_results``).

    Args:
        key: The key being merged.
        values: Its value in each item that carries it, in item order.

    Returns:
        The concatenated lists, the value(s) kept per item, or the last non-None
        value; None when every value was None (the key is then left out).
    """
    lists = [value for value in values if isinstance(value, list)]
    if len(lists) == len(values):
        return [element for value in lists for element in value]
    present = [value for value in values if value is not None]
    if not present:
        return None
    if key in _ONE_PER_ITEM:
        return present if len(present) > 1 else present[0]
    return present[-1]


def _all_failed(first: dict[str, object]) -> dict[str, object]:
    """The aggregate of a loop whose every item failed: the first failure's verdict.

    Args:
        first: The first failed item's entry.

    Returns:
        A failure entry, its words and code taken from that item.
    """
    return {
        FIELD_SUCCESS: False,
        FIELD_ERROR: first.get(FIELD_ERROR),
        FIELD_ERROR_CODE: first.get(FIELD_ERROR_CODE),
    }


def _failed_item(item_id: str, result: dict[str, object]) -> dict[str, object]:
    """One failed item as the aggregate carries it.

    Args:
        item_id: The item's step id (e.g. ``"step_2_item_1"``).
        result: Its stored entry.

    Returns:
        Its id, its error and its code.
    """
    return {
        FIELD_STEP_ID: item_id,
        FIELD_ERROR: result.get(FIELD_ERROR),
        FIELD_ERROR_CODE: result.get(FIELD_ERROR_CODE),
    }

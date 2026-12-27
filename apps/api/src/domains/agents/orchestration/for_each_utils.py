"""
FOR_EACH Iteration Pattern Utilities.

Shared utilities for FOR_EACH pattern support across orchestration modules.
Centralizes regex patterns and helper functions to avoid DRY violations.

Used by:
    - dependency_graph.py: who a step waits for, FOR_EACH expansion, $item substitution
    - held_steps.py: which steps read a pending result
    - parallel_executor.py: FOR_EACH readiness detection, wave execution
    - for_each_hitl_prep.py: how many items a loop will handle

References:
    - plan_planner.md Section 6.2: FOR_EACH Expansion
    - plan_schemas.py: ExecutionStep.for_each fields

Created: 2026-01-19
"""

import json
import re
from typing import TYPE_CHECKING, Any

from src.core.constants import FOR_EACH_ITEM_INDEX_REF, FOR_EACH_ITEM_REF
from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver

if TYPE_CHECKING:
    from src.domains.agents.orchestration.plan_schemas import ExecutionStep

# ============================================================================
# PRE-COMPILED REGEX PATTERNS (Performance optimization)
# ============================================================================
# Compile regex patterns at module load time to avoid recompilation overhead
# during hot paths (execute_plan_parallel calls these multiple times per request)

# Pattern for extracting step_id and field_path from for_each reference
# Matches: $steps.step_1.places → captures ("step_1", "places")
# Matches: $steps.step_1.data.items → captures ("step_1", "data.items")
# Matches: $steps.step_1.contacts[*] → captures ("step_1", "contacts")
# The [*] suffix is optional and stripped for backward compatibility
PATTERN_FOR_EACH_REF = re.compile(r"\$steps\.(\w+)\.(.+?)(?:\[\*\])?$")

# Pattern for extracting only provider step_id from for_each reference
# Matches: $steps.step_1.places → captures "step_1"
# Lighter pattern when only step_id is needed (no field_path extraction)
PATTERN_FOR_EACH_PROVIDER = re.compile(r"\$steps\.(\w+)\.")

# Pattern for $steps.STEP_ID references in parameters/conditions
# Used for dependency detection in extract_step_references
# Matches: $steps.search_contacts.contacts[0].email → captures "search_contacts"
PATTERN_DOLLAR_STEPS = re.compile(r"\$steps\.(\w+)(?:\.|\[)")

# Pattern for Jinja template references (used in extract_step_references)
# Matches: {% for g in steps.group.groups %} → captures "group"
# Negative lookbehind ensures we don't match $steps (that's Pattern 1)
PATTERN_JINJA_STEPS = re.compile(r"(?<!\$)(?:{{|{%)[^}]*steps\.(\w+)(?:\.|\[)")

# Pattern for $item references in for_each step parameters
# Matches: $item, $item.field, $item.field.subfield, $item[0], $item.field[0].sub
PATTERN_ITEM_REF = re.compile(rf"{re.escape(FOR_EACH_ITEM_REF)}(?:\.[\w\[\]]+)*")

# ``$item_index`` inside a text: replaced by the item's position BEFORE any ``$item``.
PATTERN_ITEM_INDEX_IN_TEXT = re.compile(re.escape(FOR_EACH_ITEM_INDEX_REF) + r"(?!\w)")

# Pattern for splitting path segments in $item.field.subfield references
# Splits on: . (dot), [ (open bracket), ] (close bracket)
PATTERN_PATH_SPLIT = re.compile(r"\.|\[|\]")


# ============================================================================
# FOR_EACH REFERENCE PARSING
# ============================================================================


def parse_for_each_reference(for_each_ref: str) -> tuple[str | None, str | None]:
    """
    Parse for_each reference to extract step_id and field_path.

    Args:
        for_each_ref: Reference string like "$steps.step_1.places" or "$steps.step_1.contacts[*]"

    Returns:
        Tuple of (step_id, field_path) or (None, None) if invalid

    Examples:
        >>> parse_for_each_reference("$steps.step_1.places")
        ("step_1", "places")

        >>> parse_for_each_reference("$steps.get_events.events")
        ("get_events", "events")

        >>> parse_for_each_reference("invalid")
        (None, None)
    """
    match = PATTERN_FOR_EACH_REF.match(for_each_ref)
    if not match:
        return None, None
    return match.group(1), match.group(2)


def item_reference_parameters(
    parameters: dict[str, Any], for_each: str | None, index: int
) -> dict[str, Any] | None:
    """The parameters with each ``$item`` reference made concrete for one item.

    ADR-335 amendment 2026-12-06. ``$item.where`` of the third item of
    ``$steps.step_1.events`` becomes ``$steps.step_1.events[2].where``: the
    reference the item's value is read from, so the semantic guard selects the item's
    card and judges it as a direct reference. A text embedding ``$item`` keeps its
    words, each embedded reference parenthesized — the resolver's embedded form —
    so its meaning is judged like any embedded reference (``value_sites``).

    Args:
        parameters: The FOR_EACH step's parameters, as written.
        for_each: The iterated reference (``$steps.step_1.events``).
        index: The item's position in the iterated list.

    Returns:
        The parameters with concrete references, or None when the iterated reference
        is not a plain step path.
    """
    step_id, field_path = parse_for_each_reference(for_each or "")
    if step_id is None or field_path is None:
        return None
    base = f"$steps.{step_id}.{field_path}[{index}]"
    return {name: _item_concrete(value, base, index) for name, value in parameters.items()}


def _item_concrete(value: Any, base: str, index: int) -> Any:
    """One parameter value with its ``$item`` references read at ``base``."""
    if isinstance(value, dict):
        return {key: _item_concrete(child, base, index) for key, child in value.items()}
    if isinstance(value, list):
        return [_item_concrete(child, base, index) for child in value]
    return _item_text(value, base, index) if isinstance(value, str) else value


def _item_text(text: str, base: str, index: int) -> object:
    """A text in the expansion's own order (``dependency_graph._substitute_text``)."""
    if text == FOR_EACH_ITEM_INDEX_REF:
        return index
    if PATTERN_ITEM_REF.fullmatch(text):
        return base + text[len(FOR_EACH_ITEM_REF) :]
    text = PATTERN_ITEM_INDEX_IN_TEXT.sub(str(index), text)
    return PATTERN_ITEM_REF.sub(
        lambda match: f"({base}{match.group(0)[len(FOR_EACH_ITEM_REF) :]})", text
    )


def get_for_each_provider_step_id(for_each_ref: str) -> str | None:
    """
    Extract provider step_id from for_each reference.

    Lighter alternative to parse_for_each_reference() when only
    step_id is needed (no field_path extraction).

    Args:
        for_each_ref: Reference like "$steps.step_1.places"

    Returns:
        Provider step_id (e.g., "step_1") or None if invalid

    Examples:
        >>> get_for_each_provider_step_id("$steps.step_1.places")
        "step_1"

        >>> get_for_each_provider_step_id("invalid")
        None
    """
    match = PATTERN_FOR_EACH_PROVIDER.match(for_each_ref)
    return match.group(1) if match else None


def reads_an_item(value: object) -> bool:
    """Whether a value IS a loop's item (``$item``, ``$item.id``, ``$item_index``), or holds one.

    A text that merely contains such a word is a text: it may be the person's own.

    Args:
        value: A step's parameters, or any value in them (objects and lists are walked).
    """
    if isinstance(value, dict):
        return any(map(reads_an_item, value.values()))
    if isinstance(value, list):
        return any(map(reads_an_item, value))
    return isinstance(value, str) and (
        value == FOR_EACH_ITEM_INDEX_REF or PATTERN_ITEM_REF.fullmatch(value) is not None
    )


# ============================================================================
# THE LIST A LOOP WALKS
# ============================================================================


def items_walked(for_each_ref: str, step_results: dict[str, dict[str, Any]]) -> list[Any] | None:
    """The items a loop walks: what its reference reads, as any parameter of the plan would.

    One reader for the loop that runs, for the count the person approves and for the cut the
    answer states, and one grammar with the parameters (``ReferenceResolver``): a list a
    parameter can read is a list a loop can walk (``$steps.step_1.contacts[0].emails``).

    Args:
        for_each_ref: The loop's reference (``$steps.step_1.places``, a final ``[*]`` allowed).
        step_results: The results of the steps that ran, by step id.

    Returns:
        The items; empty when the source found none (an empty list, a null, a blank value);
        a single value is one item. None when there is nothing to read, which is not « none
        found »: no reference to a step, a step that has not run or that failed, a field its
        result does not hold, or several lists at once (``days[*].events``).
    """
    step_id, path = parse_for_each_reference(for_each_ref)
    if step_id is None or path is None or "[*]" in path:
        return None
    try:
        value = ReferenceResolver().resolve(f"$steps.{step_id}.{path}", step_results)
    except KeyError, ValueError:
        return None
    if isinstance(value, list):
        return value
    return [value] if value else []


def is_for_each_ready_for_expansion(
    step: ExecutionStep,
    completed_steps: dict[str, dict[str, Any]],
) -> bool:
    """Whether a step is a loop whose list can be read, be it empty.

    Args:
        step: The step to check.
        completed_steps: Steps completed so far (step_id -> result dict).

    Returns:
        True once its items are known; False for a step that is no loop, and for a loop whose
        source has not run, failed, or does not hold the field it names.
    """
    if not step.for_each:
        return False
    return items_walked(step.for_each, completed_steps) is not None


# ============================================================================
# STEP REFERENCE EXTRACTION
# ============================================================================


def extract_step_references(expression: str) -> set[str]:
    """
    Extract step_ids referenced in an expression.

    Detects both DSL-style ($steps.X.field) and Jinja-style (steps.X.field)
    references. Used for implicit dependency detection.

    Args:
        expression: Python expression, Jinja template, or JSON string

    Returns:
        Set of referenced step_ids

    Examples:
        >>> extract_step_references("$steps.search.contacts[0].email")
        {"search"}

        >>> extract_step_references("$steps.a.x > $steps.b.y")
        {"a", "b"}

        >>> extract_step_references("{% for g in steps.group.groups %}")
        {"group"}
    """
    # Pattern 1: $steps.STEP_ID.field or $steps.STEP_ID[index]
    matches = set(PATTERN_DOLLAR_STEPS.findall(expression))

    # Pattern 2: Jinja templates - steps.STEP_ID.field (without $)
    matches.update(PATTERN_JINJA_STEPS.findall(expression))

    return matches


def steps_read_by(step: ExecutionStep) -> set[str]:
    """The steps whose RESULT a step reads, wherever it names them.

    Its parameters, its condition and the list it iterates over. One reader for the
    dependency graph and for the steps held behind a pending act: a place one of them forgot
    is a step that runs too early (a loop named its source in ``for_each`` alone, and the
    graph did not read it).

    Args:
        step: A step of the plan.

    Returns:
        The step ids it names, of the plan or not, possibly its own.
    """
    written = (json.dumps(step.parameters or {}), step.condition, step.for_each)
    return extract_step_references("\n".join(text for text in written if text))


# ============================================================================
# EXPORTS
# ============================================================================

__all__ = [
    # Patterns
    "PATTERN_FOR_EACH_REF",
    "PATTERN_FOR_EACH_PROVIDER",
    "PATTERN_DOLLAR_STEPS",
    "PATTERN_JINJA_STEPS",
    "PATTERN_ITEM_REF",
    "PATTERN_PATH_SPLIT",
    # Functions
    "parse_for_each_reference",
    "get_for_each_provider_step_id",
    "reads_an_item",
    "items_walked",
    "is_for_each_ready_for_expansion",
    "extract_step_references",
    "steps_read_by",
]

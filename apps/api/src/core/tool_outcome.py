"""The one reading of « did this tool call succeed? » (ADR-303), and of a step's words.

Shared by the consultation register (``domains/agents/effects/outcome.py``),
the tool metrics decorator (``infrastructure/observability/decorators.py``) and
the ReAct loop (``domains/agents/nodes/react_nodes.py``) — three readers that
used to disagree on the same payload: the register read it and said ``failed``,
the decorator never looked and said ``success="true"``, the loop read ``success``
on a dict only so a Pydantic failure counted as productive. Measured in
production on 2026-09-09: four HTTP 403s, four ``failed`` rows in the register,
and a Prometheus counter that saw four successes.

A step's WORDS have one reading too (:func:`step_words`, ADR-074 amendment
2026-12-12): a tool that publishes its own ``result`` keeps it as the step's
result, and its words then live under the reserved ``FIELD_STEP_WORDS``.

So has a refusal of the tool's own rate window (:func:`refusal_wait_of`, ADR-017
amendment 2026-12-13): the step runner, the ReAct loop and the metrics decorator
read it alike.

And « is this the whole of it? » (:func:`declared_completeness`, 2026-12-25): the judge
of a requested result and the reuse of a read each kept their own list of markers, and
neither knew the offset a text read by windows goes on from.

Lives in ``core`` because ``infrastructure`` must import it without taking a
dependency on a domain, and a domain must import it without reaching sideways.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from src.core.field_names import (
    FIELD_ERROR_CODE,
    FIELD_FOR_EACH_FAILED_ITEMS,
    FIELD_FOR_EACH_LEFT_OUT,
    FIELD_METADATA,
    FIELD_PARTIAL,
    FIELD_REFUSED_BEFORE_RUN,
    FIELD_RESULT,
    FIELD_RETRY_AFTER_SECONDS,
    FIELD_STEP_WORDS,
    FIELD_SUCCESS,
)

#: Bound on an error CODE wherever it travels: a Prometheus label, a log line,
#: a typed failure entry. A code is an identifier; a payload that puts a
#: document there must not put a document on a metric label.
TOOL_ERROR_CODE_MAX_CHARS = 64

#: Bound on the HEAD of an error message kept for a reader — the directive's
#: entries and the typed failed steps carried in the graph state. One notion,
#: so the state and the prompt cannot bound the same text differently.
TOOL_ERROR_HEAD_CHARS = 160

#: What a payload says of itself when it is a part: a flag, or where the next part starts
#: (a provider's page, a cursor, the next window of a text).
_IS_A_PART: Final = (FIELD_PARTIAL, "truncated", "has_more")
_GOES_ON_FROM: Final = ("next_page_token", "nextPageToken", "next_cursor", "next_offset")
#: What a plan's loop lists of its own: the items it never ran, those that failed.
_ITEMS_MISSING: Final = (FIELD_FOR_EACH_LEFT_OUT, FIELD_FOR_EACH_FAILED_ITEMS)
#: What it says when it is the whole, or is not.
_IS_THE_WHOLE: Final = ("retrieval_complete", "complete")


def _attribute(result: Any, name: str) -> Any:
    """``getattr`` that cannot raise — a property may blow up on access.

    Reading a result must never change the result: this predicate runs inside
    the metrics decorator's ``try``, so anything it raises would be caught by
    the tool's own error path and report a SUCCESSFUL call as failed
    (ADR-303 cold review).

    Args:
        result: Whatever the tool returned.
        name: The attribute to read.

    Returns:
        The value, or None when it cannot be read.
    """
    try:
        return getattr(result, name, None)
    except Exception:  # noqa: BLE001 - an observer never breaks the observed
        return None


def explicit_success(result: Any) -> bool:
    """False ONLY when the tool explicitly said so.

    Reads a ``UnifiedToolOutput``-like object (``.success``) or a
    ``ToolResponse``-like dict (``["success"]``). Anything else — a bare
    string, a list, ``None``, a payload that cannot be read at all — is not a
    refusal and counts as success, which is exactly how the consultation
    register has always read it.

    Args:
        result: Whatever the tool returned.

    Returns:
        ``False`` iff the payload carries ``success`` equal to ``False``.
    """
    if isinstance(result, dict):
        return result.get(FIELD_SUCCESS) is not False
    return _attribute(result, FIELD_SUCCESS) is not False


def error_code_of(result: Any) -> str | None:
    """The error code a failed result carries — for labels and logs.

    Never the message: a code is bounded and safe to put on a metric label or
    in a log line, where a message carries a URL, a name or a mailbox.

    Args:
        result: Whatever the tool returned.

    Returns:
        The code as a bounded string, or None when the payload names none.
    """
    value = (
        result.get(FIELD_ERROR_CODE)
        if isinstance(result, dict)
        else _attribute(result, FIELD_ERROR_CODE)
    )
    return str(value)[:TOOL_ERROR_CODE_MAX_CHARS] if value else None


#: The level a tool's failure is logged at, by its code: who must act on it (2026-12-26).
#: The caller's own input, or a thing that is not there, is the model's to correct and the
#: turn already tells it (INFO); the person's own setting (a connector, a switch, a grant)
#: or a door a site keeps shut is nobody's defect (INFO); a third party's failure is said
#: (WARNING); the platform's own is a defect (ERROR). Every ``ToolErrorCode`` member is
#: declared here (``core/bootstrap.validate_tool_error_codes`` refuses the boot otherwise);
#: a code no one declared, a third party's, stays a WARNING: visible, never silenced.
FAILURE_LOG_LEVELS: Final[Mapping[str, str]] = {
    # The caller wrote it.
    "INVALID_INPUT": "info",
    "MISSING_REQUIRED_PARAM": "info",
    "INVALID_PARAM_VALUE": "info",
    "CONSTRAINT_VIOLATION": "info",
    "CONFLICT": "info",
    "STALE_STATE": "info",
    "DISAMBIGUATION_REQUIRED": "info",
    "TEMPLATE_EMPTY_RESULT": "info",
    "TEMPLATE_RECURSION_LIMIT": "info",
    "TEMPLATE_EVALUATION_FAILED": "info",
    # Nothing is there.
    "NOT_FOUND": "info",
    "EMPTY_RESULT": "info",
    # The person's own setting, or a door kept shut.
    "CONNECTOR_NOT_ACTIVATED": "info",
    "CAPABILITY_DISABLED": "info",
    "UNAUTHORIZED": "info",
    "FORBIDDEN": "info",
    # A third party failed.
    "EXTERNAL_API_ERROR": "warning",
    "TIMEOUT": "warning",
    "RATE_LIMIT_EXCEEDED": "warning",
    "INVALID_RESPONSE_FORMAT": "warning",
    "DEPENDENCY_ERROR": "warning",
    # The platform's own defect.
    "INTERNAL_ERROR": "error",
    "CONFIGURATION_ERROR": "error",
    "NOT_IMPLEMENTED": "error",
}


def failure_log_level(code: str | None) -> str:
    """The level a failure with this code is logged at.

    Args:
        code: The failure's code as :func:`error_code_of` read it (any case).

    Returns:
        ``info``, ``warning`` or ``error``; ``warning`` for a code nobody declared.
    """
    return FAILURE_LOG_LEVELS.get((code or "").upper(), "warning")


def declared_completeness(payload: object) -> bool | None:
    """Whether a payload says it holds the whole of what was asked.

    A payload that says nothing proves nothing: the absence of a cursor is not an end.

    Args:
        payload: A tool's data, or its metadata.

    Returns:
        False when it says it is a part, whatever else it says; True when it says it is
        the whole; None when it says neither.
    """
    if not isinstance(payload, Mapping):
        return None
    said = [payload[key] for key in _IS_THE_WHOLE if isinstance(payload.get(key), bool)]
    if (
        False in said
        or any(payload.get(key) is True for key in _IS_A_PART)
        or any(payload.get(key) for key in (*_GOES_ON_FROM, *_ITEMS_MISSING))
    ):
        return False
    return True if said else None


def refusal_wait_of(result: Any) -> float | None:
    """The wait a call refused by its tool's own rate window names, before the tool ran.

    The tool decorator marks such a refusal: re-running the call cannot repeat an act,
    and it says when a slot frees, so a planned pure read waits for it (ADR-017
    amendment 2026-12-13). An object carries the facts in its ``metadata``, a dict
    at its top level — as the step payload does. A success, any other failure (a
    provider's 429 included) or a wait that cannot be waited (zero would loop at
    once) is None.

    Args:
        result: Whatever the tool or the step returned.

    Returns:
        The seconds until the window frees a slot, or None.
    """
    if explicit_success(result):
        return None
    facts = result if isinstance(result, dict) else _attribute(result, FIELD_METADATA)
    if not isinstance(facts, Mapping) or facts.get(FIELD_REFUSED_BEFORE_RUN) is not True:
        return None
    wait = facts.get(FIELD_RETRY_AFTER_SECONDS)
    if isinstance(wait, bool) or not isinstance(wait, int | float) or wait <= 0:
        return None
    return float(wait)


def step_words_key(entry: Mapping[str, Any]) -> str:
    """Where a stored step keeps its words: the reserved key when it carries it, else ``result``.

    A tool that publishes its own ``result`` (an MCP answer, the calculator's value)
    keeps it as the step's result, and the projection puts the step's words under
    ``FIELD_STEP_WORDS`` beside it — a reserved internal key, so no tool's own data
    (a ``message`` field of an answer) is ever read as the step's words. Every other
    step, and every entry written before the amendment, holds its words under ``result``.

    Args:
        entry: A step's stored data (``completed_steps[step_id]``), or a loop's aggregate.

    Returns:
        ``FIELD_STEP_WORDS`` or ``FIELD_RESULT``.
    """
    return FIELD_STEP_WORDS if FIELD_STEP_WORDS in entry else FIELD_RESULT


def step_words(entry: Mapping[str, Any]) -> Any:
    """A stored step's words — a sentence, or one per item for a loop's aggregate.

    Args:
        entry: A step's stored data, or a loop's aggregate.

    Returns:
        The value under :func:`step_words_key`, None when the entry has none.
    """
    return entry.get(step_words_key(entry))

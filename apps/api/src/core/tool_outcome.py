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

Lives in ``core`` because ``infrastructure`` must import it without taking a
dependency on a domain, and a domain must import it without reaching sideways.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.core.field_names import (
    FIELD_ERROR_CODE,
    FIELD_METADATA,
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

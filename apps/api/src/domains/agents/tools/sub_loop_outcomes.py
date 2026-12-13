"""What a sub-loop's tool call declared, so its message is marked as the main loop marks it.

LangChain hands a sub-loop's model only a tool's TEXT, and builds every message
``status="success"``: a declared failure read as a success, where the main ReAct loop
marks it ``status="error"`` (ADR-303). The runner's tool middleware opens ONE record per
call; the call's own result is read into it through the one predicate every reader
shares (``explicit_success``): by the middleware itself for a plain tool, by
``record_outcome`` for a wrapper that renders its result as text before LangChain sees it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from src.core.tool_outcome import explicit_success

#: The open record of the current call, None outside a sub-loop's tool call.
_RECORD: ContextVar[list[bool] | None] = ContextVar("sub_loop_tool_outcomes", default=None)


@contextmanager
def recording_outcomes() -> Iterator[list[bool]]:
    """Open the record of ONE tool call; what the call declared is appended to it.

    A list rather than a value: LangChain runs the tool in a COPY of this context, where
    setting the variable would never reach the middleware, while appending does.

    Yields:
        The record: one entry per result the call declared, False for a failure.
    """
    outcomes: list[bool] = []
    token = _RECORD.set(outcomes)
    try:
        yield outcomes
    finally:
        _RECORD.reset(token)


def record_outcome(result: Any) -> None:
    """Note whether a call's own result declared a failure, when a sub-loop records it.

    Args:
        result: Whatever the call produced (``UnifiedToolOutput``, a ``ToolResponse``
            dict...); only an explicit ``success`` equal to False is a failure.
    """
    outcomes = _RECORD.get()
    if outcomes is not None:
        outcomes.append(explicit_success(result))


def record_failure() -> None:
    """Note a call that produced no result: it raised, and its wrapper said so in text."""
    outcomes = _RECORD.get()
    if outcomes is not None:
        outcomes.append(False)


__all__ = ["record_failure", "record_outcome", "recording_outcomes"]

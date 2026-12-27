"""The charter a resident reads, and the written lines of its gestures (spec 2026-12-22).

Four versioned files of the central prompt store, read through the core's own door — the
resident's domain imports nothing of the agents:

- ``resident_charter.txt`` — the standing instruction of its loop. It tells the model the
  truth of its situation and publishes the bounds the code holds. The loop runs on the
  agents' side of the port, which renders the file with what :func:`charter_values` says.
- ``resident_gesture_lines.txt`` — what each gesture does, as the model reads it.
- ``resident_result_lines.txt`` — what a gesture answers.
- ``resident_wake_lines.txt`` — what it reads first at each wake.

Every placeholder is filled here, from the settings and the constants the code enforces:
the bound a prompt publishes is the bound the code holds, from one value (ADR-284). The
values are read at each call, so a setting an operator moves is the one the next session
is told.
"""

from __future__ import annotations

from functools import cache
from typing import Final

from src.core.config import settings
from src.core.constants import (
    CHAT_MESSAGE_MAX_LENGTH,
    ENTITY_RESOLUTION_MAX_CANDIDATES_CAP,
    HITL_EDIT_INSTRUCTIONS_MAX_CHARS,
    RESIDENT_READ_DISCUSSION_MAX_MESSAGES,
    RESIDENT_REST_LINE_MAX_CHARS,
)
from src.core.prompt_store import parse_prompt_sections, read_prompt_file

_GESTURE_LINES: Final = "resident_gesture_lines"
_RESULT_LINES: Final = "resident_result_lines"
_WAKE_LINES: Final = "resident_wake_lines"

#: The gestures of a resident, in the order its loop is offered them. Each has its line
#: in ``resident_gesture_lines.txt`` and its coroutine in ``gestures.py``.
GESTURES: Final[tuple[str, ...]] = (
    "say",
    "answer_card",
    "read_discussion",
    "write_note",
    "rewrite_note",
    "drop_note",
    "rest",
)


def charter_values() -> dict[str, str]:
    """What the charter's placeholders hold now.

    Returns:
        Each placeholder of ``resident_charter.txt`` with its value, read from the
        settings the session, the notebook and the rest enforce.
    """
    return {
        "max_steps": str(settings.resident_max_steps_per_session),
        "min_rest_seconds": str(settings.resident_min_rest_seconds),
        "max_rest_seconds": str(settings.resident_max_rest_seconds),
        "notebook_max_chars": str(settings.resident_notebook_max_chars),
    }


def gesture_descriptions() -> dict[str, str]:
    """What each gesture does, as the model reads it.

    Returns:
        The description of every line of ``resident_gesture_lines.txt``, by gesture name,
        the bounds it publishes filled from what the gestures enforce.
    """
    return {
        name: template.format(
            message_max_chars=CHAT_MESSAGE_MAX_LENGTH,
            instructions_max_chars=HITL_EDIT_INSTRUCTIONS_MAX_CHARS,
            option_max=ENTITY_RESOLUTION_MAX_CANDIDATES_CAP,
            read_max=RESIDENT_READ_DISCUSSION_MAX_MESSAGES,
            notebook_max_chars=settings.resident_notebook_max_chars,
            min_rest_seconds=settings.resident_min_rest_seconds,
            max_rest_seconds=settings.resident_max_rest_seconds,
            rest_line_max_chars=RESIDENT_REST_LINE_MAX_CHARS,
        )
        for name, template in _lines(_GESTURE_LINES).items()
    }


def result_line(key: str, **values: object) -> str:
    """One line a gesture answers, rendered.

    Args:
        key: The line's key in ``resident_result_lines.txt``.
        **values: What its placeholders hold.

    Returns:
        The rendered line.

    Raises:
        KeyError: No line carries that key, or a placeholder of the line was given no
            value — a gesture never answers a line it did not fill.
    """
    return _lines(_RESULT_LINES)[key].format(**values)


def wake_line(key: str, **values: object) -> str:
    """One line of what the resident reads at its wake, rendered.

    Args:
        key: The line's key in ``resident_wake_lines.txt``.
        **values: What its placeholders hold.

    Returns:
        The rendered line.

    Raises:
        KeyError: No line carries that key, or a placeholder was given no value.
    """
    return _lines(_WAKE_LINES)[key].format(**values)


def set_in(text: str) -> str:
    """A text a line quotes, its lines after the first set in.

    The lines the resident reads start at the margin. A text one of them quotes (a
    message, a question, a note) may hold anything, a line that reads like one of theirs
    included: set in, none of its lines can pass for one.

    Args:
        text: The quoted text.

    Returns:
        The text, every line break followed by two spaces.
    """
    return "\n  ".join(text.splitlines())


@cache
def _lines(name: str) -> dict[str, str]:
    """The ``key|template`` lines of one file; a file is immutable for a process's life."""
    return dict(parse_prompt_sections(read_prompt_file(name), 2))

"""The words of an answer the model finished, through one door (ADR-285 amendment 2026-12-22).

A structured output has a schema to fail on; a text has nothing. Declined by its provider,
cut at a limit, paused, or empty, it read as a short text, and each caller had its own idea
of it: a conversation replaced by an empty summary, a notification reduced to its links, a
translation of nothing kept for later. And a model that always thinks answers in blocks:
read with ``str(content)``, its sentence reached the reader between brackets, beside the
signature of its reasoning.

So whoever shows, stores or sends a model's words asks :func:`answered_text`: the words of a
finished answer, or ``""``, on which the caller does what it already does when a model fails.
One whose failure path is an exception asks :func:`required_answer`, which raises instead.
:func:`unanswered_reason` says why, for its log line: a declined answer is repaired in the
prompt, a cut one in the slot's output budget.

A JSON the model writes by hand is checked by whoever parses it, STRICTLY: :func:`parsable_text`
hands over a cut one, which parses only if it was whole (a complete answer at the edge of its
budget is an answer, ADR-275), never one its provider does not stand by, which parses as well as
any other. A reader that REPAIRS what it parses has no such proof, and asks
:func:`answered_text`.

A text shown while it is being written cannot be withheld: :func:`streamed_answer` hands its
words over as they come, and raises at the end when the provider did not finish it. What is
on the screen stays there, and the caller's written sentence follows it.

Only the provider's own verdict withholds an answer (``output_refusal``,
``output_truncation``), never the shape of its text: one that says nothing of its end is read.

``tests/unit/infrastructure/llm/test_answer_text_door_guard.py`` holds every reader of a
model's words to this door, or to a written reason.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterable
from typing import Any

import structlog

from src.infrastructure.llm.output_refusal import discarded_reason
from src.infrastructure.llm.output_truncation import (
    is_output_truncated,
    is_turn_paused,
    names_an_end,
)

logger = structlog.get_logger(__name__)


class NoFinishedAnswer(ValueError):
    """The model answered, and its provider did not finish the answer: the message says why."""


def unanswered_reason(message: Any) -> str | None:
    """Why a reply holds no finished answer, or None when it holds one.

    Args:
        message: The raw ``AIMessage`` the model returned.

    Returns:
        The provider's refusal (one of ``output_refusal.REFUSAL_REASONS``), ``truncated``,
        ``paused``, ``schema_unmatched``, or ``empty`` when it finished without a word; None
        for an answer. Bounded, and never a word of the answer: fit for a log line.
    """
    return _stopped_by(message) or (None if _words(message).strip() else "empty")


def answered_text(message: Any) -> str:
    """The words of a reply its provider finished, as the model wrote them.

    Args:
        message: The raw ``AIMessage`` the model returned. The reasoning, the calls and the
            other blocks of a list-shaped content are no part of its words.

    Returns:
        An exact ``str`` (ADR-266); ``""`` whenever :func:`unanswered_reason` names a reason.
    """
    return "" if unanswered_reason(message) is not None else _words(message)


def required_answer(message: Any) -> str:
    """The words of a finished answer, for a caller that fails by an exception.

    Args:
        message: The raw ``AIMessage`` the model returned.

    Returns:
        What :func:`answered_text` hands over, never empty.

    Raises:
        NoFinishedAnswer: There is no finished answer; its message is the reason alone.
    """
    if (reason := unanswered_reason(message)) is not None:
        raise NoFinishedAnswer(f"no finished answer: {reason}")
    return _words(message)


def parsable_text(message: Any) -> str:
    """The words of a reply whose reader parses them strictly: a JSON written by hand.

    Args:
        message: The raw ``AIMessage`` the model returned.

    Returns:
        An exact ``str`` (ADR-266): what was written, finished or cut; ``""`` for an answer its
        provider declined or could not match to its schema, whose reason is logged here, since
        its reader will only find nothing to parse.
    """
    if (reason := discarded_reason(message)) is not None:
        logger.warning("model_answer_discarded", reason=reason)
        return ""
    return _words(message)


async def streamed_answer(chunks: AsyncIterable[Any]) -> AsyncGenerator[str]:
    """The words of an answer shown while the model writes it, then its verdict.

    Args:
        chunks: What the model streams (``llm.astream(...)``).

    Yields:
        The words of each chunk that has some, an exact ``str`` (ADR-266): a model that thinks
        first streams dozens of chunks before its first word.

    Raises:
        NoFinishedAnswer: The provider did not finish the answer, or there was no word in it.
            Raised once the stream has ended, never at the verdict: the chunk that counts the
            tokens may come after it, and the call would go unrecorded. A refusal holds
            whatever chunk says it; how the answer ended is what the LAST chunk that names
            an end says (``names_an_end``): a frame may carry a word of its own for « not
            finished yet », and a word LIA does not know ends no answer.
    """
    declined: str | None = None
    ending: Any = None
    said = False
    async for chunk in chunks:
        declined = declined or discarded_reason(chunk)
        if names_an_end(chunk):
            ending = chunk
        if words := _words(chunk):
            said = said or bool(words.strip())
            yield words
    if reason := declined or _cut_or_paused(ending) or (None if said else "empty"):
        raise NoFinishedAnswer(f"no finished answer: {reason}")


def _stopped_by(message: Any) -> str | None:
    """What its provider says ended an answer before its time."""
    return discarded_reason(message) or _cut_or_paused(message)


def _cut_or_paused(message: Any) -> str | None:
    """How a reply ended, when its provider cut it or paused its turn."""
    if is_output_truncated(message):
        return "truncated"
    return "paused" if is_turn_paused(message) else None


def _words(message: Any) -> str:
    return str(getattr(message, "text", None) or "")


__all__ = [
    "NoFinishedAnswer",
    "answered_text",
    "parsable_text",
    "required_answer",
    "streamed_answer",
    "unanswered_reason",
]

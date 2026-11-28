"""How much of a conversation a training call reads: all of it, or its latest turns as far as fits.

A call that reads the conversation (a partner's reply, a help, a debrief, a search planned during
a rehearsal, a voice's start) is rendered with ``n`` of its earliest turns left out. The fewest
that fit are left out, the latest ``keep`` turns never, and the model is told how many (ADR-284:
one instruction, emitted only when it exists). A written call fits the slot's window less its
output budget, counted as the context guard reads it (:func:`prompt_tokens`), and each sent call
says how that count compared with the provider's (:func:`report_estimate`); a voice fits what
its provider reads at its start (``live_budget``). Nothing is ever left out to spend less (owner
directive, 24 September 2026): only what the window cannot hold.

A call repeated through a session (a partner's or a counterpart's reply, a language help) ends
its system prompt with the session's scene, above the prompt's ``DYNAMIC_CONTEXT_MARKER``: every
turn then sends the same prefix, the one each provider caches (ADR-309), and the conversation
follows in the human message. A call made once (a card, a debrief, a search) keeps its scene
beside the conversation: a cache write nothing reads again would only cost (owner decision,
25 November 2026). Both wrap their private data the same way (:func:`fiction`).
"""

import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache

import structlog
from langchain_core.messages import BaseMessage

from src.core.constants import (
    TRAINING_HISTORY_KEPT_TURNS,
    TRAINING_PROMPT_OVERHEAD_TOKENS,
    TRAINING_TOKEN_ESTIMATE_MARGIN,
)
from src.core.external_content import wrap_external_content
from src.core.prompt_store import parse_prompt_sections
from src.core.token_budget import count_external_tokens
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.infrastructure.llm.usage_metadata import tokens_from_response

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Fitted[T]:
    """A call rendered within its budget.

    Attributes:
        rendered: What is sent.
        omitted: How many of the earliest turns it does not read.
    """

    rendered: T
    omitted: int


def fit_history[T](
    render: Callable[[int], T], turns: int, fits: Callable[[T], bool], *, keep: int
) -> Fitted[T] | None:
    """The rendering with the fewest earliest turns left out that fits.

    Leaving a turn out only shortens what is read, so the fewest are found by a binary search,
    each rendering made once.

    Args:
        render: Renders the call with its ``n`` earliest turns left out, and said.
        turns: How many turns the conversation holds.
        fits: Whether a rendering fits the budget.
        keep: How many of the latest turns are never left out.

    Returns:
        The rendering and how many turns it leaves out, or None when even the latest ``keep``
        turns with the scene do not fit.
    """
    renderings: dict[int, T] = {}

    def rendered(omitted: int) -> T:
        if omitted not in renderings:
            renderings[omitted] = render(omitted)
        return renderings[omitted]

    if fits(rendered(0)):
        return Fitted(rendered(0), 0)
    most = turns - keep
    if most < 1 or not fits(rendered(most)):
        return None
    low, high = 1, most
    while low < high:
        middle = (low + high) // 2
        if fits(rendered(middle)):
            high = middle
        else:
            low = middle + 1
    return Fitted(rendered(low), low)


@cache
def _lines() -> dict[str, str]:
    return dict(parse_prompt_sections(load_prompt("training_history_lines"), 2))


def omitted_note(count: int, *, debrief: bool = False) -> str:
    """The line telling a model how many early turns it does not read; empty when none.

    Args:
        count: How many of the earliest turns are left out.
        debrief: The model debriefs the exchange rather than continuing it.

    Returns:
        The line, or an empty string when nothing is left out.
    """
    if not count:
        return ""
    return _lines()["omitted_debrief" if debrief else "omitted"].format(count=count)


def fiction(payload: Mapping[str, object]) -> str:
    """A call's private data, wrapped as external fiction: words a person or a document wrote.

    Args:
        payload: The data, serialised as JSON.

    Returns:
        The wrapped text the model reads.
    """
    return wrap_external_content(
        json.dumps(payload, ensure_ascii=False),
        source_url="private_training",
        source_type="fiction",
    )


def before_context(note: str, context: str) -> str:
    """A written call's private context, after the line saying what it leaves out.

    The line is the application's own words, so it stands outside the context, whose
    wrapper marks words a person or a document wrote.

    Args:
        note: The line from :func:`omitted_note`, empty when nothing is left out.
        context: The wrapped private context.

    Returns:
        The human message's text.
    """
    return f"{note}\n\n{context}" if note else context


def fit_written[M: Sequence[BaseMessage]](
    render: Callable[[int], M], turns: int, room: int
) -> Fitted[M] | None:
    """A written call within its slot's window, its latest exchange always read.

    Args:
        render: Renders the call's messages with its ``n`` earliest turns left out.
        turns: How many turns the call's history holds.
        room: The slot's window less its output budget, in the guard's tokens.

    Returns:
        The messages and how many turns they leave out, or None when the scene with the
        latest exchange alone outgrows the window.
    """
    return fit_history(
        render,
        turns,
        lambda messages: prompt_tokens(messages) <= room,
        keep=TRAINING_HISTORY_KEPT_TURNS,
    )


def prompt_tokens(messages: Sequence[BaseMessage]) -> int:
    """What a call's prompt holds, counted as the context guard reads it.

    The reference encoding (``count_external_tokens``, the one prompt-budget door) with room for
    another vendor's tokenizer, plus the wire's framing: an estimate that never refuses a call a
    window holds several times over, as counting bytes did.

    Args:
        messages: The call's messages, as they are sent.

    Returns:
        The tokens the guard reserves for the prompt.
    """
    return _reserved(reference_tokens(messages))


def reference_tokens(messages: Sequence[BaseMessage]) -> int:
    """What a call's messages hold in the reference encoding, before the guard's allowances.

    Args:
        messages: The call's messages, as they are sent.

    Returns:
        The tokens ``count_external_tokens`` counts in their contents.
    """
    return sum(count_external_tokens(str(message.content)) for message in messages)


def _reserved(reference: int) -> int:
    return math.ceil(reference * TRAINING_TOKEN_ESTIMATE_MARGIN) + TRAINING_PROMPT_OVERHEAD_TOKENS


def report_estimate(call_kind: str, reference: int, response: object) -> None:
    """Say how the guard's count of a sent prompt compared with the provider's.

    The margin and the framing allowance were set on one measurement (a ratio of 1.56); the
    paid proofs of 25 November 2026 read 1.43 to 1.48 on one family and 1.00 on another. Each
    call's line is the data that recalibrates them. Counts only, never a word; a provider that
    reports no usage leaves no line, since an unknown count is no ratio.

    Args:
        call_kind: The call's purpose.
        reference: The sent prompt's tokens in the reference encoding (:func:`reference_tokens`).
        response: The provider's answer, read through the one usage reader.
    """
    usage = tokens_from_response(response)
    provider = usage.prompt + usage.cached
    if not provider or not reference:
        return
    logger.info(
        "training_prompt_estimate",
        call_kind=call_kind,
        reference_tokens=reference,
        reserved_tokens=_reserved(reference),
        provider_prompt_tokens=provider,
        provider_to_reference_ratio=round(provider / reference, 3),
    )

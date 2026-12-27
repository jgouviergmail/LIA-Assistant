"""Many items judged in one request of the decision provider: the shared mechanics.

A consumer holding a subject (a message) and a list of items (a person's facts) asks one
condition per item in ONE request: the state names the subject and each item by a key,
and one Noul per item names that key. Plan 2026-12-22, lot C1; the memories are its first
client (``domains/agents/services/memory_selection.py``).

What is written once here:

- the state and the questions, keyed the way the qualification measured them
  (``m01``…, ``q_m01``…); what the caller knows an item by (``ref``) never reaches the
  provider;
- how many items one request takes. The provider documents two contexts
  (``typesafe_client``: the whole request, and the state with any one question), and the
  transport refuses a request past either before any HTTP. A consumer whose items are a
  person's own cannot let a large memory turn every request into a refusal: it asks the
  head that fits, counted with the transport's own counter and estimate, under a margin;
- the reading: every item's probability, or nothing — a partial answer decides nothing;
- the call: a refused spend or a failure is an attempt that failed, never an exception
  for the caller. A cancellation is never swallowed.

What stays with the consumer: its question, its threshold (a gate of ``JEV_GATES``),
what it does with the answer, and how it files it.

Counting costs two tokenizations an item (its text, its question): 12 ms for 200 short
items on a workstation (2026-12-22). The transport counts the request again when it
encodes it; nothing here is kept between two calls.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from pydantic import JsonValue

from src.core.exceptions import UsageLimitExceededError
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.llm.typesafe_client import (
    MAX_QUESTIONS,
    NoulQuestion,
    fits_both_contexts,
    json_tokens,
)

logger = structlog.get_logger(__name__)

#: An item's key in the state; its question is the same key behind ``q_``.
_ITEM_KEY: Final = "m{number:02d}"
_QUESTION_KEY: Final = "q_{key}"
#: The share of each documented context a request may fill. The transport's estimate is an
#: upper one already; the margin covers what counting item by item cannot see (the tokens
#: of the whole state are not exactly the sum of its members').
FITTING_SHARE: Final = 0.95


@dataclass(frozen=True, slots=True)
class JudgedItem:
    """One item offered to the judgement.

    Attributes:
        ref: What the caller knows the item by; never shown to the provider.
        text: What the provider reads.
    """

    ref: str
    text: str


def _key(number: int) -> str:
    """The key of the ``number``-th item, counted from one."""
    return _ITEM_KEY.format(number=number)


def items_state(
    subject: str, items: Sequence[JudgedItem], *, subject_key: str, holder_key: str
) -> dict[str, JsonValue]:
    """What the provider is shown: the subject, and each item's text under its key.

    Args:
        subject: What the items are judged against.
        items: The items, in the order they are keyed.
        subject_key: The state member holding the subject.
        holder_key: The state member holding the items.

    Returns:
        ``{subject_key: subject, holder_key: {"m01": text, …}}``.
    """
    held: dict[str, JsonValue] = {
        _key(number): item.text for number, item in enumerate(items, start=1)
    }
    return {subject_key: subject, holder_key: held}


def items_questions(count: int, make: Callable[[str], NoulQuestion]) -> dict[str, NoulQuestion]:
    """One condition per item, in the items' order.

    Args:
        count: How many items the state holds.
        make: The caller's question about the item held under a key.

    Returns:
        ``{"q_m01": make("m01"), …}``.
    """
    keys = (_key(number) for number in range(1, count + 1))
    return {_QUESTION_KEY.format(key=key): make(key) for key in keys}


def fitting_items(
    subject: str,
    items: Sequence[JudgedItem],
    make: Callable[[str], NoulQuestion],
    *,
    subject_key: str,
    holder_key: str,
) -> int:
    """How many items, from the first, ONE request takes.

    Both documented contexts are held to ``FITTING_SHARE`` of their limit, with the
    transport's counter and its own predicate (``fits_both_contexts``): the whole request,
    and the state with its largest question. The transport also bounds how many questions
    a request holds.

    Args:
        subject: What the items are judged against.
        items: The items, the ones to keep first.
        make: The caller's question about the item held under a key.
        subject_key: The state member holding the subject.
        holder_key: The state member holding the items.

    Returns:
        The size of the head that fits; 0 when not even one item does.
    """
    state_tokens = json_tokens({subject_key: subject, holder_key: {}})
    question_tokens = 0
    largest_question = 0
    fitting = 0
    for number, item in enumerate(items[:MAX_QUESTIONS], start=1):
        key = _key(number)
        asked = json_tokens(make(key).model_dump())
        state_tokens += json_tokens({key: item.text})
        question_tokens += asked
        largest_question = max(largest_question, asked)
        if not fits_both_contexts(
            state=state_tokens,
            questions=question_tokens,
            largest=largest_question,
            count=number,
            share=FITTING_SHARE,
        ):
            break
        fitting = number
    return fitting


def read_items(attempt: DecisionAttempt, items: Sequence[JudgedItem]) -> dict[str, float] | None:
    """Every item's probability, by what the caller knows it by.

    Args:
        attempt: The provider's attempt.
        items: The items asked, as the state was built from them.

    Returns:
        ``ref`` → probability, or None unless the attempt succeeded with EVERY answer.
    """
    if attempt.outcome != "success":
        return None
    read: dict[str, float] = {}
    for number, item in enumerate(items, start=1):
        answer = attempt.nouls.get(_QUESTION_KEY.format(key=_key(number)))
        if answer is None:
            return None
        read[item.ref] = answer.noul
    return read


async def ask_items(
    usage: JevUsage,
    snapshot: JevSnapshot,
    *,
    user_id: UUID,
    run_id: str,
    state: dict[str, JsonValue],
    questions: Mapping[str, NoulQuestion],
) -> DecisionAttempt:
    """One request for every item; a refused spend or a failure is an attempt that failed.

    Args:
        usage: The usage asking.
        snapshot: Its routing, as the operation froze it.
        user_id: The person whose usage is accounted.
        run_id: The run the spend is filed under.
        state: What the provider is shown (``items_state``).
        questions: One condition per item (``items_questions``).

    Returns:
        The attempt: ``skipped`` when the person's spend is at its ceiling,
        ``unavailable`` on any failure of the call. A cancellation passes.
    """
    try:
        return await choose_many_with_jev(
            usage=usage,
            user_id=user_id,
            run_id=run_id,
            state=state,
            questions=questions,
            snapshot=snapshot,
        )
    except UsageLimitExceededError:
        return DecisionAttempt(outcome="skipped")
    except Exception as error:  # the caller serves what it already has
        logger.info("jev_items_unavailable", usage=usage.value, error_type=type(error).__name__)
        return DecisionAttempt(outcome="unavailable")

"""What a vendor's own record states of the LLM's usage in a session on the person's key.

An agent-bound vendor bills the person, not the platform: nothing here reaches
a platform ledger. The figures are INDICATIVE, shown beside the session — and
until 2026-11-25 the screen said « tokens not reported » of sessions whose
vendor had reported them, token by token, in the record LIA already read for
the duration (measured that day on real records of both vendors).

Each vendor states them in its own shape; both readers answer the same thing:
every token the model was billed for — fresh input, cache reads, cache writes
and output, a reasoning share never added twice — and what the vendor billed
for them. A count is exact or it does not exist: a record that says its usage
is incomplete, or states no usage at all, answers nothing.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final

#: The parts of a model's usage ElevenLabs counts apart; its
#: ``output_total_reasoning_portion`` is a share of ``output_total``.
_ELEVENLABS_PARTS: Final = ("input", "input_cache_read", "input_cache_write", "output_total")


@dataclass(frozen=True, slots=True)
class LlmUsage:
    """The LLM's usage of one session, as its vendor states it.

    Attributes:
        tokens: Every token the model was billed for.
        cost_usd: What the vendor billed for them, in USD; None when it states
            the tokens and not their price.
    """

    tokens: int
    cost_usd: float | None


def _mapping(value: object) -> Mapping[str, Any]:
    """The value as a mapping, or an empty one."""
    return value if isinstance(value, Mapping) else {}


def _count(value: object) -> int | None:
    """A token count: a non-negative integer, never a boolean."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _amount(value: object) -> Decimal | None:
    """A price the vendor writes as a decimal string or a JSON number."""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def _states_no_call(entry: Mapping[str, Any]) -> bool:
    """An entry stating that no LLM ran: zero calls and no token row.

    A realtime agent's messages carry one (read 2026-12-17 on a real record:
    ``billing_mode: included``, ``call_count: 0``, ``tokens: []``) — the vendor
    says its realtime model makes no language model calls. It is no usage.
    """
    count = entry.get("call_count")
    return count == 0 and not isinstance(count, bool) and entry.get("tokens") == []


def _fishaudio_entries(record: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    """Every usage entry of a session record: one per message, then those no message carries."""
    items = record.get("items")
    for item in items if isinstance(items, list) else []:
        usage = _mapping(_mapping(item).get("llm_usage"))
        if usage and not _states_no_call(usage):
            yield usage
    apart = record.get("unattributed_llm_usage")
    for entry in apart if isinstance(apart, list) else []:
        usage = _mapping(entry)
        if not _states_no_call(usage):
            yield usage


def fishaudio_llm_usage(record: Mapping[str, Any]) -> LlmUsage | None:
    """The LLM's usage a Fish Audio session record states.

    The record states it message by message (``items[].llm_usage``) and apart
    for the calls no message carries (``unattributed_llm_usage``), each entry
    with its token rows by category and what was billed for it
    (``billable_cost_usd``), and says whether the entry is complete.

    Args:
        record: The session as ``GET /v1/agent/sessions/{id}`` returns it.

    Returns:
        The tokens and their billed cost; None when the record states no
        usage (a realtime agent's messages state zero calls), says one entry
        is incomplete, or writes a figure that is not one.
    """
    tokens = 0
    cost = Decimal(0)
    entries = 0
    for entry in _fishaudio_entries(record):
        billed = _amount(entry.get("billable_cost_usd"))
        rows = entry.get("tokens")
        if entry.get("usage_complete") is not True or billed is None or not isinstance(rows, list):
            return None
        for row in rows:
            count = _count(_mapping(row).get("tokens"))
            if count is None:
                return None
            tokens += count
        cost += billed
        entries += 1
    return LlmUsage(tokens=tokens, cost_usd=float(cost)) if entries else None


def elevenlabs_llm_usage(charging: Mapping[str, Any]) -> LlmUsage | None:
    """The LLM's usage an ElevenLabs conversation's ``charging`` states.

    The vendor counts, per model, what it generated and charged
    (``llm_usage.irreversible_generation.model_usage``) and prices the LLM's
    share apart from the call's (``llm_price``).

    Args:
        charging: ``metadata.charging`` of the conversation.

    Returns:
        The tokens and the LLM's share in USD; None when no model's usage is
        stated or a count is not one.
    """
    models = _mapping(
        _mapping(_mapping(charging.get("llm_usage")).get("irreversible_generation")).get(
            "model_usage"
        )
    )
    tokens = 0
    for usage in models.values():
        for part in _ELEVENLABS_PARTS:
            stated = _mapping(usage).get(part)
            if stated is None:
                continue
            count = _count(_mapping(stated).get("tokens"))
            if count is None:
                return None
            tokens += count
    if not models:
        return None
    price = _amount(charging.get("llm_price"))
    return LlmUsage(tokens=tokens, cost_usd=None if price is None else float(price))


__all__ = ["LlmUsage", "elevenlabs_llm_usage", "fishaudio_llm_usage"]

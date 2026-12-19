"""What a vendor's own record states of the LLM's usage on the person's key.

Until 2026-11-25 the screen said « tokens not reported » of sessions whose vendor
had reported them. The fixtures are the shapes read that day on real records of
both vendors, their figures replaced.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.live.providers.elevenlabs_live import vendor_bill_of as elevenlabs_bill_of
from src.domains.live.providers.fishaudio_live import vendor_bill_of as fishaudio_bill_of
from src.domains.live.providers.vendor_llm_usage import (
    LlmUsage,
    elevenlabs_llm_usage,
    fishaudio_llm_usage,
)

pytestmark = pytest.mark.unit


def _entry(*, complete: bool = True, billed: str = "0.009042", **tokens: int) -> dict[str, Any]:
    """One usage entry of a Fish Audio session record: token rows by category, a billed cost."""
    counts = {
        "input": 3,
        "cache_read": 0,
        "cache_write_5m": 1698,
        "cache_write_1h": 0,
        "output": 27,
    }
    return {
        "status": "complete",
        "billing_mode": "tokens",
        "usage_complete": complete,
        "cost_usd": billed,
        "billable_cost_usd": billed,
        "known_cost_usd": billed,
        "tokens": [
            {"model": "vendor/model", "category": category, "tokens": count, "cost_usd": "0"}
            for category, count in (counts | tokens).items()
        ],
    }


def _session(*entries: dict[str, Any], apart: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    """A settled session: a message the person said, then one per usage entry."""
    items: list[dict[str, Any]] = [{"type": "message", "role": "user", "llm_usage": None}]
    items += [{"type": "message", "role": "assistant", "llm_usage": entry} for entry in entries]
    return {
        "status": "completed",
        "duration_seconds": 25,
        "items": items,
        "unattributed_llm_usage": list(apart),
    }


def test_a_fish_audio_record_states_every_token_and_what_was_billed_for_them() -> None:
    usage = fishaudio_llm_usage(_session(_entry()))

    assert usage == LlmUsage(tokens=3 + 1698 + 27, cost_usd=pytest.approx(0.009042))


def test_the_calls_no_message_carries_count_too() -> None:
    """Measured on a real session: two calls of a 78 s exchange belonged to no message."""
    record = _session(
        _entry(), _entry(billed="0.001"), apart=(_entry(billed="0.0005", cache_read=2931),)
    )

    usage = fishaudio_llm_usage(record)

    assert usage is not None
    assert usage.tokens == 3 * 1728 + 2931
    assert usage.cost_usd == pytest.approx(0.009042 + 0.001 + 0.0005)


@pytest.mark.parametrize(
    "record",
    [
        # No usage is stated at all: a session nobody spoke in.
        _session(),
        # One entry says it is not complete: a total over it would not be exact.
        _session(_entry(), _entry(complete=False)),
        _session(_entry(), apart=(_entry(complete=False),)),
        # A figure that is not one.
        _session(_entry(billed="not a number")),
        _session(_entry(output=-1)),
        _session({**_entry(), "tokens": "many"}),
    ],
)
def test_a_count_that_is_not_exact_does_not_exist(record: dict[str, Any]) -> None:
    assert fishaudio_llm_usage(record) is None


def _realtime_entry() -> dict[str, Any]:
    """A message a realtime agent spoke (read 2026-12-17 on a real record): no LLM call."""
    return {
        "message_generation_id": None,
        "turn_id": None,
        "status": "complete",
        "billing_mode": "included",
        "call_count": 0,
        "unbilled_call_count": 0,
        "usage_complete": True,
        "call_ids": [],
        "cost_usd": "0",
        "billable_cost_usd": "0",
        "known_cost_usd": "0",
        "tokens": [],
    }


def test_a_realtime_agent_called_no_llm_and_its_bill_names_none() -> None:
    """A realtime call makes no language model calls (vendor, 2026-12-17): its messages
    carry an entry stating zero calls, which is no usage -- never « 0 tokens of an
    unknown model »."""
    record = _session(_realtime_entry(), _realtime_entry())

    assert fishaudio_llm_usage(record) is None
    bill = fishaudio_bill_of(record, provider_id="fishaudio")
    assert bill is not None
    assert (bill.llm_model, bill.llm_tokens, bill.llm_cost_usd) == (None, None, None)
    # A call made beside them still counts, alone.
    mixed = fishaudio_llm_usage(_session(_realtime_entry(), _entry()))
    assert mixed == LlmUsage(tokens=1728, cost_usd=pytest.approx(0.009042))


def test_the_fish_audio_bill_names_the_llms_share_and_gives_no_total() -> None:
    """The voice's share is not in the record: a total would be a guess."""
    bill = fishaudio_bill_of(_session(_entry()), provider_id="fishaudio")

    assert bill is not None
    assert (bill.llm_tokens, bill.cost_usd, bill.duration_seconds) == (1728, None, 25)
    assert bill.llm_cost_usd == pytest.approx(0.009042)
    assert bill.llm_model == "vendor/model"
    # A record without usage still states its duration, and no tokens.
    silent = fishaudio_bill_of(_session(), provider_id="fishaudio")
    assert silent is not None and (silent.llm_tokens, silent.llm_cost_usd) == (None, None)


def _charging(**parts: int) -> dict[str, Any]:
    """``metadata.charging`` of an ElevenLabs conversation, one model."""
    counts = {
        "input": 1204,
        "input_cache_read": 0,
        "input_cache_write": 0,
        "output_total": 102,
        "output_total_reasoning_portion": 40,
    }
    usage = {part: {"tokens": count, "price": 0.001} for part, count in (counts | parts).items()}
    generation = {"model_usage": {"vendor-model": usage}}
    return {
        "llm_usage": {"irreversible_generation": generation, "initiated_generation": generation},
        "llm_price": 0.00228852,
        "llm_charge": 12,
        "call_charge": 124,
        "platform_charge": 124,
    }


def test_an_elevenlabs_record_states_the_tokens_once() -> None:
    """The reasoning share is part of the output, and the generation is counted once, not
    again under what was merely initiated."""
    usage = elevenlabs_llm_usage(_charging())

    assert usage == LlmUsage(tokens=1204 + 102, cost_usd=pytest.approx(0.00228852))


def test_an_elevenlabs_record_without_a_model_states_nothing() -> None:
    """Measured: a two-second conversation carried no model usage."""
    assert elevenlabs_llm_usage({"llm_usage": {"irreversible_generation": {}}}) is None
    assert elevenlabs_llm_usage({}) is None
    assert elevenlabs_llm_usage(_charging(input=-5)) is None


def test_the_elevenlabs_bill_carries_the_tokens_beside_its_total() -> None:
    payload = {
        "metadata": {
            "cost": 136,
            "cost_fiat": 0.0248,
            "call_duration_secs": 17,
            "charging": _charging(),
        }
    }

    bill = elevenlabs_bill_of(payload, provider_id="elevenlabs")

    assert bill is not None
    assert (bill.cost_usd, bill.credits, bill.llm_tokens) == (0.0248, 136, 1306)
    assert bill.llm_cost_usd == pytest.approx(0.00228852)

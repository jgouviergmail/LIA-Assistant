"""Unit tests for CompactionService v2 hardening.

Covers behaviour introduced after the 2026-05-16 production incident:
- Per-chunk timeout via `asyncio.wait_for`.
- Exponential retry via `tenacity`, only for a call that never reached the provider on a
  client with no retry loop of its own (`caller_may_relaunch`, Q3 of 2026-10-28): a timed-out
  summary may be running and billed, and the factory's clients own their retries.
- Global timeout around `compact()` with fallback to truncation.
- Consolidation of previous "compaction #N" SystemMessages without losing them
  when the merge falls back to truncation.
- What the summarizer reads of a message (its words and its calls, one way for every
  provider), and a summary its provider did not finish (2026-12-22).

Phase: F4.5 — Compaction v2
Created: 2026-05-18
"""

from __future__ import annotations

import asyncio
from datetime import UTC
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from src.core.constants import (
    COMPACTION_SUMMARY_MARKER,
    COMPACTION_TOOL_OUTPUT_TRUNCATE_CHARS_DEFAULT,
)
from src.domains.agents.services.compaction_service import CompactionService
from tests.helpers.model_answers import REASONING, SIGNATURE, cut, declined, in_blocks, wordless


def _pin_chunk_bound(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    """A chunk's call is bounded by the compaction slot: pin it short."""
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.llm_call_timeout_seconds",
        lambda _slot: seconds,
    )


def _pin_global_bound(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    """The whole compaction yields to the slot: pin the bound it arrives at."""
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service._global_bound_seconds",
        lambda: seconds,
    )


@pytest.fixture
def service() -> CompactionService:
    """CompactionService with a deterministic token counter for v2 tests."""
    svc = CompactionService()
    svc._token_counter = MagicMock()
    svc._token_counter.count_messages_tokens.return_value = 50_000
    svc._token_counter.count_message_tokens.side_effect = lambda m: 1_000
    svc._token_counter.count_tokens.side_effect = lambda t: max(1, len(t) // 4)
    return svc


# ============================================================================
# Per-chunk timeout
# ============================================================================


async def test_summarize_chunk_times_out(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """When llm.ainvoke hangs longer than per-chunk timeout, raise TimeoutError."""
    _pin_chunk_bound(monkeypatch, 0.05)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 1)

    async def hang(*_a: object, **_kw: object) -> None:
        await asyncio.sleep(2)
        raise AssertionError("should have timed out")

    fake_llm = MagicMock()
    fake_llm.ainvoke = AsyncMock(side_effect=hang)

    with pytest.raises(TimeoutError):
        await service._summarize_chunk(fake_llm, "x", "en", config={})


async def test_summarize_chunk_never_relaunches_a_timed_out_call(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """A summary that timed out may be running and billed: it is never sent again (Q3)."""
    _pin_chunk_bound(monkeypatch, 0.05)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 3)
    monkeypatch.setattr("src.core.config.settings.compaction_retry_backoff_base_seconds", 0.01)

    async def hang(*_a: object, **_kw: object) -> None:
        await asyncio.sleep(2)

    llm = MagicMock(spec=["ainvoke"])  # no retry loop of its own (the Ollama shape)
    llm.ainvoke = AsyncMock(side_effect=hang)

    with pytest.raises(TimeoutError):
        await service._summarize_chunk(llm, "x", "en", config={})

    assert llm.ainvoke.await_count == 1


async def test_summarize_chunk_leaves_a_failed_call_to_a_client_owning_its_retries(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """The factory's clients already spent the relaunch budget: one layer of retries only."""
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 3)
    monkeypatch.setattr("src.core.config.settings.compaction_retry_backoff_base_seconds", 0.01)
    refused = httpx.ConnectError("refused", request=httpx.Request("POST", "http://x"))

    llm = MagicMock(spec=["ainvoke", "max_retries"])
    llm.max_retries = 2
    llm.ainvoke = AsyncMock(side_effect=refused)

    with pytest.raises(httpx.ConnectError):
        await service._summarize_chunk(llm, "x", "en", config={})

    assert llm.ainvoke.await_count == 1


# ============================================================================
# Retry on a call that never left
# ============================================================================


async def test_summarize_chunk_retries_then_succeeds(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """A call that never reached the provider is sent again, within the relaunch budget."""
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 3)
    monkeypatch.setattr("src.core.config.settings.compaction_retry_backoff_base_seconds", 0.01)

    fake_response = MagicMock(
        text="summary text",
        usage_metadata={"input_tokens": 10, "output_tokens": 5},  # the real shape: a mapping
    )
    calls = {"n": 0}

    async def flaky(*_a: object, **_kw: object):
        calls["n"] += 1
        if calls["n"] < 3:
            raise httpx.ConnectError("refused", request=httpx.Request("POST", "http://x"))
        return fake_response

    fake_llm = MagicMock(spec=["ainvoke"])
    fake_llm.ainvoke = AsyncMock(side_effect=flaky)

    summary, pt, ct = await service._summarize_chunk(fake_llm, "x", "en", config={})
    assert summary == "summary text"
    assert pt == 10
    assert ct == 5
    assert calls["n"] == 3


async def test_summarize_chunk_exhausts_retries(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """When every attempt is refused, the last exception is re-raised."""
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 2)
    monkeypatch.setattr("src.core.config.settings.compaction_retry_backoff_base_seconds", 0.01)

    async def always_fail(*_a: object, **_kw: object) -> None:
        raise httpx.ConnectError("refused", request=httpx.Request("POST", "http://x"))

    fake_llm = MagicMock(spec=["ainvoke"])
    fake_llm.ainvoke = AsyncMock(side_effect=always_fail)

    with pytest.raises(httpx.ConnectError):
        await service._summarize_chunk(fake_llm, "x", "en", config={})
    assert fake_llm.ainvoke.await_count == 2


# ============================================================================
# Global timeout + truncation fallback (Task 1.3)
# ============================================================================


async def test_compact_global_timeout_falls_back_to_truncation(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """When _compact_impl_llm exceeds the global budget, compact() returns strategy='truncation'."""
    _pin_global_bound(monkeypatch, 0.1)
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 1)
    monkeypatch.setattr("src.core.config.settings.compaction_chunk_max_tokens", 100_000)

    async def slow(*_a: object, **_kw: object):
        await asyncio.sleep(1)
        return MagicMock(
            text="should never arrive",
            usage_metadata={"input_tokens": 1, "output_tokens": 1},
        )

    fake_llm = MagicMock()
    fake_llm.ainvoke = AsyncMock(side_effect=slow)
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.get_llm",
        lambda _t: fake_llm,
    )
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.load_prompt",
        lambda _name: "Summarize.",
    )

    msgs = [HumanMessage(content=f"msg {i}: " + "x " * 200, id=f"h{i}") for i in range(30)]
    result = await service.compact(
        messages=msgs, preserve_recent_n=5, language="en", zone=UTC, config={}
    )
    assert result.strategy == "truncation"
    assert "truncated" in result.summary.lower()
    assert result.consolidated_previous_summaries is False


async def test_compact_llm_unexpected_failure_falls_back_to_truncation(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """A non-retryable exception inside _compact_impl_llm routes through the truncation fallback."""
    _pin_global_bound(monkeypatch, 10.0)
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 1)
    monkeypatch.setattr("src.core.config.settings.compaction_chunk_max_tokens", 100_000)

    fake_llm = MagicMock()
    fake_llm.ainvoke = AsyncMock(side_effect=RuntimeError("provider misconfigured"))
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.get_llm",
        lambda _t: fake_llm,
    )
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.load_prompt",
        lambda _name: "Summarize.",
    )

    msgs = [HumanMessage(content=f"msg {i}", id=f"h{i}") for i in range(20)]
    result = await service.compact(
        messages=msgs, preserve_recent_n=5, language="en", zone=UTC, config={}
    )
    assert result.strategy == "truncation"
    assert "RuntimeError" in result.summary or "truncated" in result.summary.lower()


async def test_truncation_fallback_preserves_previous_summaries_flag(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """The truncation fallback always sets consolidated_previous_summaries=False, even with prior summaries present."""
    _pin_global_bound(monkeypatch, 0.05)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 1)
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_chunk_max_tokens", 100_000)

    async def slow(*_a: object, **_kw: object):
        await asyncio.sleep(1)
        return MagicMock(text="x", usage_metadata={"input_tokens": 1, "output_tokens": 1})

    fake_llm = MagicMock()
    fake_llm.ainvoke = AsyncMock(side_effect=slow)
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.get_llm",
        lambda _t: fake_llm,
    )
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.load_prompt",
        lambda _name: "Summarize.",
    )

    prior = SystemMessage(
        content="[Conversation history compacted — compaction #1.] PRIOR_KEY_42",
        id="prior-1",
    )
    msgs = [prior] + [HumanMessage(content=f"msg {i}", id=f"h{i}") for i in range(30)]
    result = await service.compact(
        messages=msgs, preserve_recent_n=5, language="en", zone=UTC, config={}
    )
    assert result.strategy == "truncation"
    assert result.consolidated_previous_summaries is False


# ============================================================================
# Consolidation of previous summaries (Task 1.5)
# ============================================================================


async def test_previous_compaction_summaries_are_consolidated(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """Prior 'compaction #N' SystemMessages get folded into the merge prompt.

    On success, `consolidated_previous_summaries=True` so the node will know it
    can remove the prior summaries from state without losing context.
    """
    monkeypatch.setattr("src.core.config.settings.compaction_include_previous_summaries", True)
    _pin_global_bound(monkeypatch, 10.0)
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 1)
    monkeypatch.setattr("src.core.config.settings.compaction_chunk_max_tokens", 100_000)

    captured_prompts: list[str] = []

    async def echo(messages_arg, config=None):
        text = " | ".join(getattr(m, "content", "") for m in messages_arg)
        captured_prompts.append(text)
        return MagicMock(
            text=f"MERGED[{text[:300]}]",
            usage_metadata={"input_tokens": 10, "output_tokens": 5},  # the real shape: a mapping
        )

    fake_llm = MagicMock()
    fake_llm.ainvoke = AsyncMock(side_effect=echo)
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.get_llm",
        lambda _t: fake_llm,
    )
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.load_prompt",
        lambda _name: "Summarize.",
    )

    prior = SystemMessage(
        content="[Conversation history compacted — compaction #1.] PRIOR_MARKER_77",
        id="prior-1",
    )
    msgs = [prior] + [HumanMessage(content=f"msg {i}", id=f"h{i}") for i in range(30)]
    result = await service.compact(
        messages=msgs, preserve_recent_n=5, language="en", zone=UTC, config={}
    )
    # `single_chunk_with_merge` is emitted when a single chunk was produced
    # but a merge step still ran to consolidate prior summaries — it tags the
    # difference from a true multi-chunk LLM workload for Grafana.
    assert result.strategy in {"single_chunk", "multi_chunk", "single_chunk_with_merge"}
    assert result.consolidated_previous_summaries is True
    # The merge step (the second LLM call) included the prior summary text.
    assert any("PRIOR_MARKER_77" in prompt for prompt in captured_prompts)


async def test_no_previous_summaries_keeps_consolidated_flag_false(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService
) -> None:
    """When no prior compaction summary exists, consolidated_previous_summaries=False."""
    monkeypatch.setattr("src.core.config.settings.compaction_include_previous_summaries", True)
    _pin_global_bound(monkeypatch, 10.0)
    _pin_chunk_bound(monkeypatch, 5.0)
    monkeypatch.setattr("src.core.config.settings.compaction_max_retries", 1)
    monkeypatch.setattr("src.core.config.settings.compaction_chunk_max_tokens", 100_000)

    async def ok(*_a, **_kw):
        return MagicMock(
            text="summary",
            usage_metadata={"input_tokens": 10, "output_tokens": 5},  # the real shape: a mapping
        )

    fake_llm = MagicMock()
    fake_llm.ainvoke = AsyncMock(side_effect=ok)
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.get_llm",
        lambda _t: fake_llm,
    )
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.load_prompt",
        lambda _name: "Summarize.",
    )

    msgs = [HumanMessage(content=f"msg {i}", id=f"h{i}") for i in range(20)]
    result = await service.compact(
        messages=msgs, preserve_recent_n=5, language="en", zone=UTC, config={}
    )
    assert result.strategy in {"single_chunk", "multi_chunk"}
    assert result.consolidated_previous_summaries is False


# ============================================================================
# What the summarizer reads of a message
# ============================================================================

_CALL = {"name": "get_events_tool", "args": {"when": "Tuesday"}, "id": "toolu_01"}


def test_an_answer_in_blocks_is_summarized_from_its_words(service: CompactionService) -> None:
    """Two thirds of what a summarizer was sent were signatures (measured 2026-12-22)."""
    said = service._format_messages_for_summary([in_blocks("The dentist is on Tuesday.")], zone=UTC)

    assert said == "[ai] The dentist is on Tuesday."


@pytest.mark.parametrize(
    "content",
    [
        "Let me look.",
        [
            REASONING,
            {"type": "text", "text": "Let me look."},
            {"type": "server_tool_use", "id": "srv_1", "name": "tool_search", "input": {"q": "x"}},
            {"type": "tool_search_tool_result", "tool_use_id": "srv_1", "content": [SIGNATURE]},
            {"type": "tool_use", "id": "toolu_01", "name": "get_events_tool", "input": {}},
        ],
    ],
    ids=["beside-the-content", "in-the-content"],
)
def test_a_call_is_told_the_same_whatever_shape_its_provider_gave_it(
    service: CompactionService, content: str | list[dict[str, object]]
) -> None:
    calling = AIMessage(content=content, tool_calls=[_CALL])

    said = service._format_messages_for_summary([calling], zone=UTC)

    assert said == (
        "[ai] Let me look.\n"
        '[{"name": "get_events_tool", "args": {"when": "Tuesday"}, "id": "toolu_01"}]'
    )


def test_a_long_call_is_cut_where_a_long_result_is(service: CompactionService) -> None:
    long = "x" * (COMPACTION_TOOL_OUTPUT_TRUNCATE_CHARS_DEFAULT + 500)
    calling = AIMessage(content="", tool_calls=[{**_CALL, "args": {"body": long}}])
    result = ToolMessage(content=long, tool_call_id="toolu_01")

    called, answered = service._format_messages_for_summary([calling, result], zone=UTC).split(
        "\n\n"
    )

    assert called.endswith("[... truncated tool call ...]")
    assert answered.endswith("[... truncated tool output ...]")
    assert max(len(called), len(answered)) < len(long)


# ============================================================================
# A summary its provider did not finish
# ============================================================================


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (declined("## Summary\n- Half a fact"), "cyber"),
        (cut("## Summary\n- Half a fact"), "truncated"),
        (wordless(), "empty"),
    ],
    ids=["declined", "cut", "wordless"],
)
async def test_an_unfinished_summary_never_replaces_the_conversation(
    monkeypatch: pytest.MonkeyPatch, service: CompactionService, reply: AIMessage, reason: str
) -> None:
    """The messages it stands for are deleted: what it lacks is lost for good.

    The notice says so and quotes the person's words; the summaries of earlier compactions,
    which a finished merge replaces, stay where they are.
    """
    monkeypatch.setattr("src.core.config.settings.compaction_include_previous_summaries", True)
    _pin_global_bound(monkeypatch, 10.0)
    _pin_chunk_bound(monkeypatch, 5.0)
    finished = in_blocks("## Summary\n- A whole fact")
    fake_llm = MagicMock()
    # The chunk is summarized, its merge with the earlier summary is not.
    fake_llm.ainvoke = AsyncMock(side_effect=[finished, reply])
    monkeypatch.setattr(
        "src.domains.agents.services.compaction_service.get_llm", lambda _t: fake_llm
    )
    prior = SystemMessage(content=f"{COMPACTION_SUMMARY_MARKER} #1.] An older fact", id="prior-1")
    msgs = [prior] + [HumanMessage(content=f"msg {i}", id=f"h{i}") for i in range(20)]

    result = await service.compact(
        messages=msgs, preserve_recent_n=5, language="en", zone=UTC, config={}
    )

    assert result.strategy == "truncation"
    assert f"(no finished answer: {reason})" in result.summary
    assert "Half a fact" not in result.summary
    assert result.consolidated_previous_summaries is False
    assert fake_llm.ainvoke.await_count == 2, "a declined or cut summary is never asked again"

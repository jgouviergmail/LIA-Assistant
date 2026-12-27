"""A model call that was cancelled is no failure of its provider (ADR-303).

From langchain-core 1.6 on, a cancelled ``ainvoke`` ends its run through ``on_llm_error``
with the cancellation, as a cancelled stream always did. Read as a failure, a person
stopping a turn, a wall clock ending a wait or the drain at shutdown counted as provider
errors — the share ``LLMAPIFailureRateHigh`` pages on — and each wrote a zero-token
« error / unknown » row beside its turn.

A cancellation is said as itself: nothing counts it as a failure and no failure row is
written. What the provider had already reported of the call's usage is still spend, and
is recorded under the kind ``cancelled``.

A stream has a second way to be cancelled, which the library has always told the same
callback: its READER leaves before the end (a person stops a question being written, a
voice sentence is cut while it is spoken), the generator is closed where it rests, and the
run ends on ``GeneratorExit``. It is the same fact, read the same way.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any, cast
from uuid import uuid4

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult, LLMResult
from langchain_core.runnables import RunnableConfig
from prometheus_client import REGISTRY
from pydantic import Field
from structlog.testing import capture_logs

from src.core.field_names import FIELD_LLM_PROVIDER
from src.infrastructure.observability.callbacks import (
    MetricsCallbackHandler,
    TokenTrackingCallback,
)
from src.infrastructure.observability.error_taxonomy import (
    CANCELLED,
    LLM_FAILURE_KINDS,
    classify_llm_error,
)

pytestmark = pytest.mark.unit

MODEL = "cancel-probe-model"
NODE = "cancel_probe_node"


class _Tracker:
    """A tracker that records what it was told, nothing more."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def record_node_tokens(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)


def _reported(prompt_tokens: int) -> LLMResult:
    """What a stream had reported of its usage when it was cancelled."""
    usage = {"input_tokens": prompt_tokens, "output_tokens": 1, "total_tokens": prompt_tokens + 1}
    reply = AIMessage(content="", usage_metadata=usage, response_metadata={"model_name": MODEL})
    return LLMResult(generations=[[ChatGeneration(message=reply)]])


def _errors_counted(provider: str) -> float:
    """Every provider error counted for ``provider``, whatever its kind."""
    return sum(
        REGISTRY.get_sample_value(
            "llm_api_errors_total", {"provider": provider, "error_type": kind}
        )
        or 0.0
        for kind in LLM_FAILURE_KINDS
    )


def _calls_counted(status: str) -> float:
    labels = {"model": MODEL, "node_name": NODE, "status": status}
    return REGISTRY.get_sample_value("llm_api_calls_total", labels) or 0.0


async def _started(provider: str) -> tuple[MetricsCallbackHandler, Any]:
    callback = MetricsCallbackHandler(node_name=NODE)
    run_id = uuid4()
    await callback.on_chat_model_start(
        {},
        [],
        run_id=run_id,
        metadata={FIELD_LLM_PROVIDER: provider},
        invocation_params={"model": MODEL},
    )
    return callback, run_id


class TestTheReaderSaysACancellation:
    def test_a_cancelled_call_is_named_as_one(self) -> None:
        assert classify_llm_error(asyncio.CancelledError()) == CANCELLED
        assert CANCELLED in LLM_FAILURE_KINDS

    def test_a_stream_its_reader_left_is_named_as_one(self) -> None:
        assert classify_llm_error(GeneratorExit()) == CANCELLED

    async def test_a_wall_clock_that_ended_the_wait_stays_a_timeout(self) -> None:
        """``asyncio.timeout`` cancels the call and raises a timeout FROM that cancellation."""
        with pytest.raises(TimeoutError) as ended:
            async with asyncio.timeout(0.001):
                await asyncio.sleep(1)

        assert isinstance(ended.value.__cause__, asyncio.CancelledError)
        assert classify_llm_error(ended.value) == "timeout"


class TestNothingCountsItAsAFailure:
    async def test_no_error_and_no_failed_call_is_counted(self) -> None:
        callback, run_id = await _started("cancel-probe-a")
        failed_before = _calls_counted("error")

        with capture_logs() as logs:
            await callback.on_llm_error(asyncio.CancelledError(), run_id=run_id)

        assert _errors_counted("cancel-probe-a") == 0
        assert _calls_counted("error") == failed_before
        assert not [entry for entry in logs if entry["event"] == "llm_api_call_failed"]
        assert not callback.start_times and not callback.pricing_snapshots

    async def test_a_real_failure_is_still_counted(self) -> None:
        callback, run_id = await _started("cancel-probe-b")
        failed_before = _calls_counted("error")

        await callback.on_llm_error(TimeoutError(), run_id=run_id)

        assert _errors_counted("cancel-probe-b") == 1
        assert _calls_counted("error") == failed_before + 1

    async def test_no_failure_row_is_written(self) -> None:
        tracker = _Tracker()
        callback = TokenTrackingCallback(tracker, "run-cancelled")  # type: ignore[arg-type]
        run_id = uuid4()
        await callback.on_chat_model_start({}, [[]], run_id=run_id, metadata={})

        await callback.on_llm_error(asyncio.CancelledError(), run_id=run_id)

        assert tracker.calls == []
        assert str(run_id) not in callback._call_context

    async def test_the_run_is_settled_once_whatever_follows(self) -> None:
        """A late end of the same run writes nothing more: the run was settled."""
        tracker = _Tracker()
        callback = TokenTrackingCallback(tracker, "run-cancelled")  # type: ignore[arg-type]
        run_id = uuid4()
        await callback.on_chat_model_start({}, [[]], run_id=run_id, metadata={})

        await callback.on_llm_error(asyncio.CancelledError(), run_id=run_id)
        await callback.on_llm_error(TimeoutError(), run_id=run_id)

        assert tracker.calls == []


class _NeverAnswers(BaseChatModel):
    """A model whose call starts and never ends, so the caller can cancel it."""

    started: asyncio.Event = Field(default_factory=asyncio.Event)

    @property
    def _llm_type(self) -> str:
        return "never-answers"

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        raise NotImplementedError

    async def _agenerate(self, *args: Any, **kwargs: Any) -> ChatResult:
        self.started.set()
        await asyncio.sleep(3600)
        raise AssertionError("the call was meant to be cancelled")


class _SaysAFewWords(BaseChatModel):
    """A model that streams three chunks, so a reader can leave after the first."""

    @property
    def _llm_type(self) -> str:
        return "says-a-few-words"

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        raise NotImplementedError

    async def _astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ChatGenerationChunk]:
        for word in ("one ", "two ", "three"):
            yield ChatGenerationChunk(message=AIMessageChunk(content=word))


class TestThroughTheLibraryItself:
    async def test_a_call_cancelled_while_it_waits_leaves_no_trace_of_a_failure(self) -> None:
        """The library's own callback manager, whatever it tells of a cancellation."""
        tracker = _Tracker()
        model = _NeverAnswers()
        config: RunnableConfig = {
            "callbacks": [
                TokenTrackingCallback(tracker, "run-cancelled"),  # type: ignore[arg-type]
                MetricsCallbackHandler(node_name=NODE),
            ],
            "metadata": {FIELD_LLM_PROVIDER: "cancel-probe-d"},
        }

        call = asyncio.create_task(model.ainvoke("anything", config=config))
        await model.started.wait()
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call

        assert tracker.calls == []
        assert _errors_counted("cancel-probe-d") == 0

    async def test_a_stream_its_reader_left_leaves_no_trace_of_a_failure(self) -> None:
        """The reader takes one chunk and closes the stream: the library ends the run itself."""
        tracker = _Tracker()
        config: RunnableConfig = {
            "callbacks": [
                TokenTrackingCallback(tracker, "run-left"),  # type: ignore[arg-type]
                MetricsCallbackHandler(node_name=NODE),
            ],
            "metadata": {FIELD_LLM_PROVIDER: "cancel-probe-e"},
        }
        stream = cast(
            "AsyncGenerator[AIMessageChunk]",
            _SaysAFewWords().astream("anything", config=config),
        )

        with capture_logs() as logs:
            first = await anext(stream)
            await stream.aclose()

        assert first.content == "one "
        assert tracker.calls == []
        assert _errors_counted("cancel-probe-e") == 0
        assert not [entry for entry in logs if entry["event"] == "llm_api_call_failed"]
        assert [entry for entry in logs if entry["event"] == "llm_api_call_cancelled"]


class TestWhatTheProviderReportedIsStillSpend:
    async def test_the_reported_usage_is_recorded_under_its_kind(self) -> None:
        tracker = _Tracker()
        callback = TokenTrackingCallback(tracker, "run-cancelled")  # type: ignore[arg-type]
        run_id = uuid4()
        await callback.on_chat_model_start(
            {}, [[]], run_id=run_id, metadata={"langgraph_node": "response"}
        )

        await callback.on_llm_error(asyncio.CancelledError(), run_id=run_id, response=_reported(40))

        (row,) = tracker.calls
        assert (row["status"], row["failure_kind"]) == ("error", CANCELLED)
        assert (row["prompt_tokens"], row["model_name"]) == (40, MODEL)

    async def test_its_tokens_are_counted_and_the_call_is_counted_as_cancelled(self) -> None:
        callback, run_id = await _started("cancel-probe-c")
        labels = {"model": MODEL, "node_name": NODE, "token_type": "prompt_tokens"}
        before = REGISTRY.get_sample_value("llm_tokens_consumed_total", labels) or 0.0
        failed, cancelled = _calls_counted("error"), _calls_counted(CANCELLED)

        await callback.on_llm_error(asyncio.CancelledError(), run_id=run_id, response=_reported(40))

        assert REGISTRY.get_sample_value("llm_tokens_consumed_total", labels) == before + 40
        assert _errors_counted("cancel-probe-c") == 0
        assert (_calls_counted("error"), _calls_counted(CANCELLED)) == (failed, cancelled + 1)

"""A truncated structured output is a refusal, never a rescue (ADR-275).

``json_recovery`` closes an open JSON structure mechanically, so a payload cut
at the provider's output budget used to validate as a SHORTER document —
rendered, stored and announced complete. These tests pin the two halves of the
fix: the predicate reads the provider's own verdict (five shapes, each read in
the installed adapter), and it runs BEFORE any rescue can shorten the answer.
"""

from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage
from openai.types.chat import ChatCompletion
from pydantic import BaseModel, ValidationError

from src.infrastructure.llm.output_truncation import (
    is_failed_parse_truncated,
    is_output_truncated,
    is_turn_paused,
)
from src.infrastructure.llm.structured_output import (
    StructuredOutputError,
    StructuredOutputRefusedError,
    StructuredOutputTruncatedError,
    _get_json_mode_fallback,
    _get_native_structured_output,
    _structured_via_auto_tool,
    get_structured_output_with_retry,
)

pytestmark = [pytest.mark.unit]


class _Report(BaseModel):
    """A schema whose cut payload closes into a valid, shorter document."""

    title: str
    items: list[str]


class TestThePredicateReadsTheProvidersVerdict:
    """Five adapters spell « output budget exhausted » five ways."""

    @pytest.mark.parametrize(
        ("shape", "metadata"),
        [
            ("openai_chat", {"finish_reason": "length"}),
            ("google", {"finish_reason": "MAX_TOKENS"}),
            ("anthropic", {"stop_reason": "max_tokens"}),
            ("ollama", {"done_reason": "length"}),
            (
                "openai_responses",
                {
                    "status": "incomplete",
                    "incomplete_details": {"reason": "max_output_tokens"},
                },
            ),
        ],
    )
    def test_every_provider_shape_is_read(self, shape: str, metadata: dict[str, Any]) -> None:
        assert is_output_truncated(AIMessage(content="{", response_metadata=metadata)), shape

    @pytest.mark.parametrize(
        "metadata",
        [
            {"finish_reason": "stop"},
            {"finish_reason": "tool_calls"},
            {"finish_reason": "content_filter"},
            {"stop_reason": "end_turn"},
            {"stop_reason": "tool_use"},
            {"done_reason": "stop"},
            {"status": "completed"},
            {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}},
            {"status": "incomplete"},
            {},
        ],
    )
    def test_any_other_stop_is_not_a_truncation(self, metadata: dict[str, Any]) -> None:
        assert not is_output_truncated(AIMessage(content="{}", response_metadata=metadata))

    def test_anything_without_usable_metadata_is_not_a_truncation(self) -> None:
        """Doubt never invents a refusal: no message, no metadata, no verdict."""
        assert not is_output_truncated(None)
        assert not is_output_truncated("length")

        class _NoMetadata:
            pass

        assert not is_output_truncated(_NoMetadata())

        class _WrongType:
            response_metadata = "length"

        assert not is_output_truncated(_WrongType())


def _failed_parse(response: object | None = None) -> ValidationError:
    """The error the OpenAI SDK's own parse raises, as langchain-openai hands it on."""
    try:
        _Report.model_validate_json('{"title": "Quar')
    except ValidationError as error:
        if response is not None:
            # What langchain-openai does to the SDK's exception (``e.response = ...``).
            error.__dict__["response"] = response
        return error
    raise AssertionError("a cut JSON must not validate")


class TestAParseThatFailedInsideTheCallReadsTheProvidersBody:
    """The SDK parsed the answer before any message existed (LS-2 proof, 2026-11-25)."""

    def test_the_responses_api_verdict_is_read_from_the_attached_body(self) -> None:
        body = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
        assert is_failed_parse_truncated(_failed_parse(httpx.Response(200, json=body)))

    @pytest.mark.parametrize(
        "body",
        [
            {"status": "completed", "incomplete_details": None},
            {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}},
            {"status": "incomplete"},
            ["not", "a", "response"],
        ],
    )
    def test_any_other_body_is_not_a_budget_stop(self, body: object) -> None:
        assert not is_failed_parse_truncated(_failed_parse(httpx.Response(200, json=body)))

    def test_no_response_or_an_unreadable_one_says_nothing(self) -> None:
        """Doubt never invents a refusal."""
        assert not is_failed_parse_truncated(_failed_parse())
        assert not is_failed_parse_truncated(_failed_parse(httpx.Response(200, text="<html>")))
        assert not is_failed_parse_truncated(_failed_parse("not an http response"))
        assert not is_failed_parse_truncated(RuntimeError("anything"))

    def test_the_chat_completions_parse_says_it_by_its_own_type(self) -> None:
        completion = ChatCompletion.model_construct(
            id="chatcmpl-1", choices=[], created=1, model="m", object="chat.completion"
        )
        assert is_failed_parse_truncated(openai.LengthFinishReasonError(completion=completion))


class _FakeStructured:
    """The ``with_structured_output`` wrapper the buffered path awaits."""

    def __init__(self, bundle: dict[str, Any]) -> None:
        self._bundle = bundle

    async def ainvoke(self, messages: Any, **_: Any) -> dict[str, Any]:
        return self._bundle


class _FakeLLM:
    """The attributes the native path reads, and the wrapper it builds."""

    model_name = "gpt-test"

    def __init__(self, bundle: dict[str, Any]) -> None:
        self._bundle = bundle

    def with_structured_output(self, schema: Any, **_: Any) -> _FakeStructured:
        return _FakeStructured(self._bundle)


class TestTheRefusalHappensBeforeAnyRescue:
    """The closable prefix WOULD validate — measured; it must never be returned."""

    @staticmethod
    def _cut_bundle() -> dict[str, Any]:
        raw = AIMessage(
            content='{"title": "Report", "items": ["a", "b", "c"',
            response_metadata={"finish_reason": "length"},
        )
        return {"raw": raw, "parsed": None, "parsing_error": ValueError("unterminated")}

    async def test_the_buffered_path_refuses_a_cut_payload(self) -> None:
        llm = _FakeLLM(self._cut_bundle())
        with pytest.raises(StructuredOutputTruncatedError) as excinfo:
            await _get_native_structured_output(
                llm=llm,  # type: ignore[arg-type]
                messages=[],
                schema=_Report,
                provider="openai",
            )
        assert excinfo.value.schema_name == "_Report"
        assert excinfo.value.provider == "openai"
        assert isinstance(excinfo.value, StructuredOutputError)

    async def test_an_answer_the_provider_parsed_whole_is_kept_despite_the_verdict(self) -> None:
        """No false positive: the object closed BEFORE the budget stopped the stream.

        A complete payload loses nothing, and refusing it would cost a valid
        document and a second bill. The verdict is only consulted once no
        complete answer exists.
        """
        raw = AIMessage(
            content='{"title": "Report", "items": ["a"]}',
            response_metadata={"finish_reason": "length"},
        )
        bundle = {"raw": raw, "parsed": _Report(title="Report", items=["a"]), "parsing_error": None}
        result = await _get_native_structured_output(
            llm=_FakeLLM(bundle),  # type: ignore[arg-type]
            messages=[],
            schema=_Report,
            provider="openai",
        )
        assert result.items == ["a"]

    async def test_the_same_payload_without_the_verdict_is_still_rescued(self) -> None:
        """The falsifier: only the provider's verdict turns a rescue into a refusal."""
        bundle = self._cut_bundle()
        bundle["raw"] = AIMessage(
            content='{"title": "Report", "items": ["a", "b", "c"',
            response_metadata={"finish_reason": "stop"},
        )
        rescued = await _get_native_structured_output(
            llm=_FakeLLM(bundle),  # type: ignore[arg-type]
            messages=[],
            schema=_Report,
            provider="openai",
        )
        assert rescued.items == ["a", "b", "c"]

    async def test_the_auto_tool_path_refuses_a_cut_answer(self) -> None:
        raw = AIMessage(content="", response_metadata={"stop_reason": "max_tokens"})

        class _Bound:
            async def ainvoke(self, payload: Any, **_: Any) -> AIMessage:
                return raw

        class _LLM:
            def bind_tools(self, tools: Any, tool_choice: str) -> _Bound:
                return _Bound()

        with pytest.raises(StructuredOutputTruncatedError):
            await _structured_via_auto_tool(
                llm=_LLM(),  # type: ignore[arg-type]
                messages=[],
                schema=_Report,
                reasoning_emit=None,
                provider="anthropic",
            )

    async def test_the_auto_tool_path_keeps_a_complete_tool_call(self) -> None:
        """A tool call that validates is complete, whatever the stop reason."""
        raw = AIMessage(
            content="",
            response_metadata={"stop_reason": "max_tokens"},
            tool_calls=[
                {
                    "name": "_Report",
                    "args": {"title": "Report", "items": ["a"]},
                    "id": "call_1",
                    "type": "tool_call",
                }
            ],
        )

        class _Bound:
            async def ainvoke(self, payload: Any, **_: Any) -> AIMessage:
                return raw

        class _LLM:
            def bind_tools(self, tools: Any, tool_choice: str) -> _Bound:
                return _Bound()

        result = await _structured_via_auto_tool(
            llm=_LLM(),  # type: ignore[arg-type]
            messages=[],
            schema=_Report,
            reasoning_emit=None,
            provider="anthropic",
        )
        assert result is not None and result.items == ["a"]

    async def test_the_auto_tool_path_still_returns_none_on_an_ordinary_miss(self) -> None:
        """A model that simply declined the tool is not a truncation."""
        raw = AIMessage(
            content="I would rather chat", response_metadata={"stop_reason": "end_turn"}
        )

        class _Bound:
            async def ainvoke(self, payload: Any, **_: Any) -> AIMessage:
                return raw

        class _LLM:
            def bind_tools(self, tools: Any, tool_choice: str) -> _Bound:
                return _Bound()

        assert (
            await _structured_via_auto_tool(
                llm=_LLM(),  # type: ignore[arg-type]
                messages=[],
                schema=_Report,
                reasoning_emit=None,
                provider="anthropic",
            )
            is None
        )


class TestARefusedAutoToolRequestKeepsItsFallback:
    """OpenAI's buffered request is a different request (no stream, no reasoning
    summary): a 4xx of the streamed auto-tool call does not condemn it. Only a
    Claude that refuses the forced tool has no other door, so only there is the
    refusal final."""

    class _Refused(Exception):
        status_code = 400

    @classmethod
    def _llm(cls) -> Any:
        refused = cls._Refused()

        class _Bound:
            async def ainvoke(self, payload: Any, **_: Any) -> AIMessage:
                raise refused

        class _LLM:
            def bind_tools(self, tools: Any, tool_choice: str) -> _Bound:
                return _Bound()

        return _LLM()

    async def test_a_refusal_with_another_door_hands_over_to_it(self) -> None:
        assert (
            await _structured_via_auto_tool(
                llm=self._llm(),
                messages=[],
                schema=_Report,
                reasoning_emit=None,
                provider="openai",
            )
            is None
        )

    async def test_a_refusal_on_the_last_door_is_final(self) -> None:
        with pytest.raises(StructuredOutputRefusedError) as caught:
            await _structured_via_auto_tool(
                llm=self._llm(),
                messages=[],
                schema=_Report,
                reasoning_emit=None,
                provider="anthropic",
                last_door=True,
            )
        assert caught.value.status_code == 400


class TestTheJsonModeFallbackRefusesItToo:
    """Ollama and Perplexity parse text by hand — the same rescue, the same trap.

    This path is worse than the native one: ``json_recovery`` is called
    DELIBERATELY here, its own comment naming truncation as a case it handles.
    A cut answer therefore validated as a shorter object without even a
    parsing error to notice.
    """

    @staticmethod
    def _llm(metadata: dict[str, Any]) -> Any:
        cut = AIMessage(
            content='{"title": "Report", "items": ["a", "b", "c"',
            response_metadata=metadata,
        )

        class _LLM:
            model_name = "qwen3"

            def bind(self, **_: Any) -> _LLM:
                return self

            async def ainvoke(self, messages: Any, **_: Any) -> AIMessage:
                return cut

        return _LLM()

    async def test_a_cut_json_answer_is_refused(self) -> None:
        with pytest.raises(StructuredOutputTruncatedError):
            await _get_json_mode_fallback(
                llm=self._llm({"done_reason": "length"}),
                messages=[],
                schema=_Report,
                provider="ollama",
            )

    async def test_the_same_answer_that_merely_stopped_is_still_recovered(self) -> None:
        """The falsifier: recovery still works when the provider says it finished."""
        result = await _get_json_mode_fallback(
            llm=self._llm({"done_reason": "stop"}),
            messages=[],
            schema=_Report,
            provider="ollama",
        )
        assert result.items == ["a", "b", "c"]

    async def test_a_whole_json_answer_is_kept_despite_the_verdict(self) -> None:
        """No false positive here either: bare ``json.loads`` succeeded."""
        whole = AIMessage(
            content='{"title": "Report", "items": ["a"]}',
            response_metadata={"done_reason": "length"},
        )

        class _LLM:
            model_name = "qwen3"

            def bind(self, **_: Any) -> _LLM:
                return self

            async def ainvoke(self, messages: Any, **_: Any) -> AIMessage:
                return whole

        result = await _get_json_mode_fallback(
            llm=_LLM(),  # type: ignore[arg-type]
            messages=[],
            schema=_Report,
            provider="ollama",
        )
        assert result.items == ["a"]


class TestTheRetryWrapperNeverRetriesIt:
    """A truncation is deterministic: each retry is paid in full for nothing."""

    async def test_a_truncation_is_raised_on_the_first_attempt(self) -> None:
        door = AsyncMock(
            side_effect=StructuredOutputTruncatedError(
                "cut", provider="openai", schema_name="_Report"
            )
        )
        with patch("src.infrastructure.llm.structured_output.get_structured_output", door):
            with pytest.raises(StructuredOutputTruncatedError):
                await get_structured_output_with_retry(
                    llm=object(),  # type: ignore[arg-type]
                    messages=[],
                    schema=_Report,
                    provider="openai",
                    max_retries=3,
                )
        assert door.await_count == 1

    async def test_an_ordinary_structured_failure_is_still_retried(self) -> None:
        door = AsyncMock(
            side_effect=StructuredOutputError("nope", provider="openai", schema_name="_Report")
        )
        with patch("src.infrastructure.llm.structured_output.get_structured_output", door):
            with pytest.raises(StructuredOutputError):
                await get_structured_output_with_retry(
                    llm=object(),  # type: ignore[arg-type]
                    messages=[],
                    schema=_Report,
                    provider="openai",
                    max_retries=3,
                )
        assert door.await_count == 3


class TestAPausedTurnIsNotAnAnswer:
    """A provider that runs a tool itself may pause a long turn (ADR-404 amendment).

    Anthropic stops such a reply with ``stop_reason: "pause_turn"``: it is unfinished,
    and the turn continues when the reply is sent back as is. Only that explicit verdict
    counts; doubt never invents a pause.
    """

    def test_the_provider_s_pause_is_read(self) -> None:
        assert is_turn_paused(AIMessage("", response_metadata={"stop_reason": "pause_turn"}))

    @pytest.mark.parametrize(
        "metadata",
        [
            {"stop_reason": "end_turn"},
            {"stop_reason": "tool_use"},
            {"stop_reason": "max_tokens"},
            {"finish_reason": "stop"},
            {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
            {},
        ],
    )
    def test_any_other_stop_is_not_a_pause(self, metadata: dict[str, Any]) -> None:
        assert not is_turn_paused(AIMessage("", response_metadata=metadata))

    @pytest.mark.parametrize("message", [None, "text", object()])
    def test_anything_without_metadata_is_not_a_pause(self, message: object) -> None:
        assert not is_turn_paused(message)

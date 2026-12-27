"""A truncated structured output is a refusal, never a rescue (ADR-275).

``json_recovery`` closes an open JSON structure mechanically, so a payload cut
at the provider's output budget used to validate as a SHORTER document —
rendered, stored and announced complete. These tests pin the two halves of the
fix: the predicate reads the provider's own verdict (each shape read in the
installed adapter), and it runs BEFORE any rescue can shorten the answer.
"""

from collections.abc import Iterator
from typing import Any, get_args
from unittest.mock import AsyncMock, patch

import httpx
import openai
import pytest
from anthropic.types import StopReason
from anthropic.types.beta import BetaStopReason
from google.genai.types import FinishReason
from langchain_core.messages import AIMessage
from openai.types.chat import ChatCompletion
from openai.types.chat.chat_completion import Choice
from openai.types.responses import ResponseStatus
from openai.types.responses.response import IncompleteDetails
from pydantic import BaseModel, ValidationError
from structlog.testing import capture_logs

from src.core.config import settings
from src.core.constants import MODEL_STOP_WORD_LOG_MAX_CHARS, MODEL_STOP_WORDS_SAID_MAX
from src.infrastructure.llm import output_truncation
from src.infrastructure.llm.answer_text import answered_text
from src.infrastructure.llm.output_refusal import provider_refusal
from src.infrastructure.llm.output_truncation import (
    is_failed_parse_interrupted,
    is_failed_parse_truncated,
    is_generation_interrupted,
    is_output_truncated,
    is_schema_unmatched,
    is_turn_paused,
    may_close_a_cut_call,
    names_an_end,
    unknown_stop,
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
    """Each provider has its own words for an answer it cut."""

    @pytest.mark.parametrize(
        ("shape", "metadata"),
        [
            ("openai_chat", {"finish_reason": "length"}),
            ("google", {"finish_reason": "MAX_TOKENS"}),
            ("google_to_continue", {"finish_reason": "CONTINUATION"}),
            ("deepseek_no_resource", {"finish_reason": "insufficient_system_resource"}),
            ("deepseek_aborted", {"finish_reason": "aborted"}),
            ("anthropic", {"stop_reason": "max_tokens"}),
            ("anthropic_full_window", {"stop_reason": "model_context_window_exceeded"}),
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
            {"stop_reason": "schema_enforcement_failed"},
            {"done_reason": "stop"},
            {"status": "completed"},
            {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}},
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


class TestAnAnswerTheProviderInterrupted:
    """DeepSeek may interrupt an answer and return it with an HTTP 200 (API reference,
    2026-12-22). Cut for whoever reads it; no limit of the request is to blame."""

    @pytest.mark.parametrize("word", ["insufficient_system_resource", "aborted"])
    def test_the_providers_words_are_read(self, word: str) -> None:
        assert is_generation_interrupted(
            AIMessage(content="{", response_metadata={"finish_reason": word})
        )

    @pytest.mark.parametrize(
        "metadata",
        [
            {"finish_reason": "length"},
            {"finish_reason": "stop"},
            {"stop_reason": "model_context_window_exceeded"},
            {"done_reason": "length"},
            {},
        ],
    )
    def test_a_limit_or_a_finished_answer_is_not_one(self, metadata: dict[str, Any]) -> None:
        assert not is_generation_interrupted(AIMessage(content="{", response_metadata=metadata))

    def test_doubt_never_invents_one(self) -> None:
        assert not is_generation_interrupted(None)
        assert not is_generation_interrupted("aborted")


#: A word no SDK declares and no vendor documents: what a provider adds tomorrow.
_NEW_WORD = "tidal_pause"
_STOP_FIELDS = ("stop_reason", "finish_reason", "done_reason")


@pytest.fixture
def nothing_said_yet(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A worker that has met no unknown word, and a logger the capture can read."""
    from tests.support.structlog_capture import fresh_module_logger

    monkeypatch.setattr(output_truncation, "_unknown_stops_said", set())
    yield from fresh_module_logger(output_truncation)


class TestAnAnswerThatEndedOnAWordNobodyKnows:
    """A provider that adds a way to end an answer says it in a word of its own. Read as
    nothing, that answer was a finished one (ADR-275 amendment 2026-12-23): it is an
    interruption, for every reader of a cut, and the same request may be asked again."""

    @pytest.mark.parametrize("field", _STOP_FIELDS)
    def test_it_is_an_interruption_whatever_field_says_it(self, field: str) -> None:
        reply = AIMessage(content="{", response_metadata={field: _NEW_WORD})

        assert unknown_stop(reply) == _NEW_WORD
        assert is_generation_interrupted(reply)
        assert is_output_truncated(reply)

    def test_a_reason_the_sdk_has_no_name_for_is_one(self) -> None:
        """langchain-google-genai writes a number its SDK cannot name this way."""
        reply = AIMessage(content="{", response_metadata={"finish_reason": "UNKNOWN_23"})

        assert is_generation_interrupted(reply)

    def test_a_known_word_beside_it_does_not_hide_it(self) -> None:
        """Anthropic's adapter writes its word in two fields: one that disagrees counts."""
        reply = AIMessage(
            content="{", response_metadata={"stop_reason": "end_turn", "finish_reason": _NEW_WORD}
        )

        assert is_generation_interrupted(reply)

    @pytest.mark.parametrize(
        ("metadata", "said"),
        [
            ({"status": "incomplete", "incomplete_details": {"reason": _NEW_WORD}}, _NEW_WORD),
            ({"status": "incomplete", "incomplete_details": None}, "incomplete"),
            ({"status": "incomplete"}, "incomplete"),
        ],
        ids=["a-new-reason", "no-detail", "no-field"],
    )
    def test_an_incomplete_answer_whose_reason_nobody_reads_is_one(
        self, metadata: dict[str, Any], said: str
    ) -> None:
        reply = AIMessage(content="{", response_metadata=metadata)

        assert unknown_stop(reply) == said
        assert is_generation_interrupted(reply)
        assert is_output_truncated(reply)

    @pytest.mark.parametrize("word", ["", None, 0, 23, ["stop"], {"reason": "stop"}])
    @pytest.mark.parametrize("field", _STOP_FIELDS)
    def test_a_field_that_holds_no_word_says_nothing(self, field: str, word: object) -> None:
        reply = AIMessage(content="{}", response_metadata={field: word})

        assert unknown_stop(reply) is None
        assert not is_generation_interrupted(reply)

    def test_the_word_handed_over_is_bounded(self) -> None:
        reply = AIMessage(content="", response_metadata={"finish_reason": "x" * 500})

        assert unknown_stop(reply) == "x" * MODEL_STOP_WORD_LOG_MAX_CHARS

    def test_doubt_still_invents_nothing(self) -> None:
        assert unknown_stop(None) is None
        assert unknown_stop(_NEW_WORD) is None

        class _WrongType:
            response_metadata = _NEW_WORD

        assert unknown_stop(_WrongType()) is None


class TestAResponseThatNeverCompleted:
    """The Responses API names five states that are no finished answer; four were read
    by nobody (the fifth, ``incomplete``, is read through its reason)."""

    @pytest.mark.parametrize("status", ["failed", "cancelled", "in_progress", "queued"])
    @pytest.mark.parametrize("field", ["status", "finish_reason"])
    def test_it_is_an_interruption(self, field: str, status: str) -> None:
        reply = AIMessage(content="{", response_metadata={field: status})

        assert is_generation_interrupted(reply)
        assert is_output_truncated(reply)
        assert unknown_stop(reply) is None, "a declared state is no unknown word"

    def test_a_completed_one_is_not(self) -> None:
        reply = AIMessage(
            content="{}", response_metadata={"status": "completed", "finish_reason": "completed"}
        )

        assert not is_output_truncated(reply)


@pytest.mark.usefixtures("nothing_said_yet")
class TestAnUnknownWordIsSaidOnce:
    """Whoever keeps the vocabulary learns the word from a log line, not from an outage
    report: once per word and per worker, with what names the provider."""

    def test_the_line_names_the_field_the_word_and_the_provider(self) -> None:
        reply = AIMessage(
            content="",
            response_metadata={
                "finish_reason": _NEW_WORD,
                "model_provider": "deepseek",
                "model_name": "deepseek-flash",
            },
        )

        with capture_logs() as lines:
            unknown_stop(reply)
            is_output_truncated(reply)
            unknown_stop(reply)

        assert lines == [
            {
                "event": "model_stop_word_unknown",
                "log_level": "warning",
                "field": "finish_reason",
                "word": _NEW_WORD,
                "provider": "deepseek",
                "model": "deepseek-flash",
            }
        ]

    def test_another_word_or_another_field_is_another_line(self) -> None:
        with capture_logs() as lines:
            unknown_stop(AIMessage(content="", response_metadata={"finish_reason": "one"}))
            unknown_stop(AIMessage(content="", response_metadata={"finish_reason": "two"}))
            unknown_stop(AIMessage(content="", response_metadata={"done_reason": "one"}))

        assert [(line["field"], line["word"]) for line in lines] == [
            ("finish_reason", "one"),
            ("finish_reason", "two"),
            ("done_reason", "one"),
        ]

    def test_a_provider_that_invents_a_word_per_answer_cannot_flood_the_log(self) -> None:
        with capture_logs() as lines:
            for index in range(MODEL_STOP_WORDS_SAID_MAX + 5):
                reply = AIMessage(content="", response_metadata={"finish_reason": f"w{index}"})
                assert is_generation_interrupted(reply), "the verdict never depends on the log"

        assert len(lines) == MODEL_STOP_WORDS_SAID_MAX

    def test_a_known_word_says_nothing(self) -> None:
        with capture_logs() as lines:
            is_output_truncated(AIMessage(content="", response_metadata={"finish_reason": "stop"}))
            is_output_truncated(
                AIMessage(content="", response_metadata={"finish_reason": "length"})
            )

        assert lines == []


@pytest.mark.usefixtures("nothing_said_yet")
class TestAWordItsOperatorDeclared:
    """A compatible gateway may end EVERY answer on a word of its own.

    Read as unknown, each of its answers would be withheld until the word is sorted in
    the code. Its operator declares it (``LLM_FINISHED_STOP_WORDS``): the word then ends
    a finished answer, for every reader. Nothing else moves: another unknown word is
    still an interruption, and a word LIA sorts keeps the meaning LIA gives it.
    """

    @pytest.fixture(autouse=True)
    def _declared(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "llm_finished_stop_words", [_NEW_WORD])

    @pytest.mark.parametrize("field", ["stop_reason", "finish_reason", "done_reason"])
    def test_it_ends_a_finished_answer_whatever_field_says_it(self, field: str) -> None:
        reply = AIMessage(content="Paris.", response_metadata={field: _NEW_WORD})

        with capture_logs() as lines:
            assert unknown_stop(reply) is None
            assert not is_generation_interrupted(reply)
            assert not is_output_truncated(reply)
            assert not may_close_a_cut_call(reply)
            assert answered_text(reply) == "Paris."
        assert lines == []

    def test_another_unknown_word_is_still_an_interruption(self) -> None:
        reply = AIMessage(content="Paris.", response_metadata={"finish_reason": "another_word"})

        assert unknown_stop(reply) == "another_word"
        assert answered_text(reply) == ""

    def test_the_raw_spelling_of_the_setting_never_matches_a_fragment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The validated setting is a list: read as its comma-separated line, a word would
        match any piece of it."""
        monkeypatch.setattr(settings, "llm_finished_stop_words", f"{_NEW_WORD},other")
        reply = AIMessage(content="Paris.", response_metadata={"finish_reason": "pause"})

        assert unknown_stop(reply) == "pause"

    @pytest.mark.parametrize("sorted_word", ["length", "max_tokens", "aborted"])
    def test_a_word_lia_sorts_keeps_its_meaning(
        self, monkeypatch: pytest.MonkeyPatch, sorted_word: str
    ) -> None:
        monkeypatch.setattr(settings, "llm_finished_stop_words", [sorted_word])
        reply = AIMessage(content="Paris.", response_metadata={"finish_reason": sorted_word})

        assert is_output_truncated(reply)
        assert answered_text(reply) == ""


class TestACallClaudeMayHaveClosedItself:
    """Claude's API hands a call back as an object, closed whatever ended the reply: only
    a stop that says the model finished its calls leaves one usable."""

    @pytest.mark.parametrize("stop", ["max_tokens", "model_context_window_exceeded", _NEW_WORD])
    def test_a_cut_or_a_stop_nobody_knows_leaves_no_call_usable(self, stop: str) -> None:
        assert may_close_a_cut_call(AIMessage(content="", response_metadata={"stop_reason": stop}))

    @pytest.mark.parametrize(
        "metadata",
        [
            {"stop_reason": "tool_use"},
            {"stop_reason": "end_turn"},
            {"stop_reason": "pause_turn"},
            {"finish_reason": _NEW_WORD},
            {"done_reason": _NEW_WORD},
            {"finish_reason": "length"},
            {},
        ],
    )
    def test_any_other_reply_keeps_its_calls(self, metadata: dict[str, Any]) -> None:
        """Every other provider sends a call as the text its adapter read to the end."""
        assert not may_close_a_cut_call(AIMessage(content="", response_metadata=metadata))


class TestAChunkThatNamesAnEnd:
    """A stream is judged on its end: the last chunk whose provider names one."""

    @pytest.mark.parametrize(
        "metadata",
        [
            {"stop_reason": "end_turn"},
            {"finish_reason": "stop"},
            {"finish_reason": _NEW_WORD},
            {"done_reason": "stop"},
            {"status": "completed"},
            {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
        ],
    )
    def test_it_carries_a_word_in_a_stop_field_or_a_status(self, metadata: dict[str, Any]) -> None:
        assert names_an_end(AIMessage(content="", response_metadata=metadata))

    @pytest.mark.parametrize(
        "metadata",
        [{}, {"finish_reason": None}, {"finish_reason": ""}, {"model_name": "m"}, {"status": 3}],
    )
    def test_any_other_chunk_does_not(self, metadata: dict[str, Any]) -> None:
        assert not names_an_end(AIMessage(content="words", response_metadata=metadata))
        assert not names_an_end(None)


#: DeepSeek's API reference (create-chat-completion, read 2026-12-23): no SDK types it.
_DEEPSEEK_FINISH_REASONS = (
    "stop",
    "length",
    "content_filter",
    "tool_calls",
    "insufficient_system_resource",
    "aborted",
)
#: Ollama's source (``llm/server.go``, ``DoneReason``) and its API reference for a model
#: loaded or unloaded with no message, read 2026-12-23.
_OLLAMA_DONE_REASONS = ("stop", "length", "load", "unload")


class TestEveryStopTheSdksDeclareIsSorted:
    """Three cut answers went unread because nobody looked at the list (2026-12-22).

    Since 2026-12-23 a word LIA does not know ends no answer. So an SDK upgrade that
    brings a new stop fails here until someone says, in ``output_truncation``, what LIA
    reads it as: until then every answer ending on it would be refused.
    """

    @pytest.mark.parametrize(
        ("field", "declared", "cut", "interrupted"),
        [
            (
                "stop_reason",
                (*get_args(StopReason), *get_args(BetaStopReason), "schema_enforcement_failed"),
                {"max_tokens", "model_context_window_exceeded"},
                set(),
            ),
            (
                "finish_reason",
                (*get_args(StopReason), *get_args(BetaStopReason), "schema_enforcement_failed"),
                {"max_tokens", "model_context_window_exceeded"},
                set(),
            ),
            (
                "finish_reason",
                get_args(Choice.model_fields["finish_reason"].annotation),
                {"length"},
                set(),
            ),
            (
                "finish_reason",
                get_args(ResponseStatus),
                set(),
                {"failed", "cancelled", "in_progress", "queued"},
            ),
            (
                "finish_reason",
                tuple(FinishReason.__members__),
                {"MAX_TOKENS", "CONTINUATION"},
                set(),
            ),
            (
                "finish_reason",
                _DEEPSEEK_FINISH_REASONS,
                {"length"},
                {"insufficient_system_resource", "aborted"},
            ),
            ("done_reason", _OLLAMA_DONE_REASONS, {"length"}, set()),
        ],
        ids=[
            "anthropic",
            "anthropic-copied",
            "openai-chat",
            "openai-responses",
            "google",
            "deepseek",
            "ollama",
        ],
    )
    def test_every_declared_stop_is_known_and_read_as_declared_here(
        self, field: str, declared: tuple[str, ...], cut: set[str], interrupted: set[str]
    ) -> None:
        def reply(word: str) -> AIMessage:
            return AIMessage(content="", response_metadata={field: word})

        assert [word for word in declared if unknown_stop(reply(word))] == []
        assert {word for word in declared if is_generation_interrupted(reply(word))} == interrupted
        assert {word for word in declared if is_output_truncated(reply(word))} == cut | interrupted

    def test_every_reason_of_an_incomplete_response_is_read(self) -> None:
        declared = get_args(get_args(IncompleteDetails.model_fields["reason"].annotation)[0])
        assert declared, "the SDK names the reasons of an incomplete response"

        for reason in declared:
            reply = AIMessage(
                content="",
                response_metadata={
                    "status": "incomplete",
                    "incomplete_details": {"reason": reason},
                },
            )
            assert unknown_stop(reply) is None, reason
            assert is_output_truncated(reply) or provider_refusal(reply), reason

    def test_every_stop_a_refusal_is_read_from_is_a_known_word(self) -> None:
        """``output_refusal`` owns what a declined answer says; its words are known here."""
        from src.infrastructure.llm.output_refusal import _GEMINI_STOPPED

        for word in (*_GEMINI_STOPPED, "refusal", "content_filter"):
            assert (
                unknown_stop(AIMessage(content="", response_metadata={"finish_reason": word}))
                is None
            ), word


class TestASchemaTheProviderCouldNotMatch:
    """A third unfinished stop, said by the models after Claude 5.5 (2026-12-21)."""

    def test_the_providers_verdict_is_read(self) -> None:
        stopped = AIMessage(
            content='{"title": "Quar',
            response_metadata={"stop_reason": "schema_enforcement_failed"},
        )
        assert is_schema_unmatched(stopped)
        assert not is_turn_paused(stopped)

    @pytest.mark.parametrize(
        "metadata",
        [{"stop_reason": "end_turn"}, {"stop_reason": "max_tokens"}, {"finish_reason": "stop"}, {}],
    )
    def test_any_other_stop_is_not_one(self, metadata: dict[str, Any]) -> None:
        assert not is_schema_unmatched(AIMessage(content="{}", response_metadata=metadata))

    def test_doubt_never_invents_one(self) -> None:
        assert not is_schema_unmatched(None)
        assert not is_schema_unmatched("schema_enforcement_failed")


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

    @pytest.mark.parametrize(
        "body",
        [
            {"status": "incomplete", "incomplete_details": {"reason": _NEW_WORD}},
            {"status": "incomplete"},
            {"status": "failed"},
            {"status": "cancelled"},
        ],
        ids=["a-new-reason", "no-reason", "failed", "cancelled"],
    )
    def test_an_answer_that_never_ended_is_read_from_the_body_too(
        self, body: dict[str, Any]
    ) -> None:
        """No limit of the request is to blame: an interruption, never a budget stop."""
        error = _failed_parse(httpx.Response(200, json=body))

        assert is_failed_parse_interrupted(error)
        assert not is_failed_parse_truncated(error)

    @pytest.mark.parametrize(
        "body",
        [
            {"status": "completed", "incomplete_details": None},
            {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
            {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}},
            ["not", "a", "response"],
        ],
    )
    def test_any_other_body_is_no_interruption(self, body: object) -> None:
        assert not is_failed_parse_interrupted(_failed_parse(httpx.Response(200, json=body)))
        assert not is_failed_parse_interrupted(_failed_parse())
        assert not is_failed_parse_interrupted(RuntimeError("anything"))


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

    async def test_an_interrupted_payload_is_not_rescued_and_may_be_asked_again(self) -> None:
        """Refused like a cut, but not as « too long »: a meeting's synthesis the provider
        interrupted would otherwise be failed for good."""
        bundle = self._cut_bundle()
        bundle["raw"] = AIMessage(
            content='{"title": "Report", "items": ["a", "b", "c"',
            response_metadata={"finish_reason": "insufficient_system_resource"},
        )
        with pytest.raises(StructuredOutputError) as excinfo:
            await _get_native_structured_output(
                llm=_FakeLLM(bundle),  # type: ignore[arg-type]
                messages=[],
                schema=_Report,
                provider="deepseek",
            )
        assert not isinstance(
            excinfo.value, StructuredOutputTruncatedError | StructuredOutputRefusedError
        )
        assert "interrupted" in str(excinfo.value)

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
                provider="anthropic",
            )

    @pytest.mark.parametrize(
        ("metadata", "kept"),
        [({"finish_reason": "length"}, True), ({"stop_reason": "max_tokens"}, False)],
        ids=["read_to_its_end", "closed_by_claude"],
    )
    async def test_the_auto_tool_path_keeps_a_call_it_knows_to_be_whole(
        self, metadata: dict[str, str], kept: bool
    ) -> None:
        """An adapter reads a call to the end of its text, or refuses it. Claude's API closes a
        cut one itself, and asks that no call be used unless it stopped on ``tool_use``."""
        raw = AIMessage(
            content="",
            response_metadata=metadata,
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

        try:
            result = await _structured_via_auto_tool(
                llm=_LLM(),  # type: ignore[arg-type]
                messages=[],
                schema=_Report,
                provider="anthropic",
            )
        except StructuredOutputTruncatedError:
            result = None
        assert (result is not None and result.items == ["a"]) is kept

    async def test_an_ordinary_miss_on_the_auto_tool_path_is_no_truncation(self) -> None:
        """A model that simply declined the tool is refused as a miss, never as a cut."""
        raw = AIMessage(
            content="I would rather chat", response_metadata={"stop_reason": "end_turn"}
        )

        class _Bound:
            async def ainvoke(self, payload: Any, **_: Any) -> AIMessage:
                return raw

        class _LLM:
            def bind_tools(self, tools: Any, tool_choice: str) -> _Bound:
                return _Bound()

        with pytest.raises(StructuredOutputError) as caught:
            await _structured_via_auto_tool(
                llm=_LLM(),  # type: ignore[arg-type]
                messages=[],
                schema=_Report,
                provider="anthropic",
            )
        assert not isinstance(caught.value, StructuredOutputTruncatedError)


class TestARefusedAutoToolRequestIsFinal:
    """A Claude that refuses the forced tool has no other door: the auto-tool request
    is the last one, and its refusal is said as itself."""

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

    async def test_a_refusal_is_final(self) -> None:
        with pytest.raises(StructuredOutputRefusedError) as caught:
            await _structured_via_auto_tool(
                llm=self._llm(),
                messages=[],
                schema=_Report,
                provider="anthropic",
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

    async def test_an_interrupted_json_answer_is_refused_without_being_too_long(self) -> None:
        with pytest.raises(StructuredOutputError) as excinfo:
            await _get_json_mode_fallback(
                llm=self._llm({"finish_reason": "aborted"}),
                messages=[],
                schema=_Report,
                provider="deepseek",
            )
        assert not isinstance(excinfo.value, StructuredOutputTruncatedError)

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

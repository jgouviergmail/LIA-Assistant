"""A model's words are read through one door, and only once it finished them.

ADR-285 amendment 2026-12-22. A reader of free text has no schema to fail on: a declined
answer, a cut one or none at all looked like a short text, and each caller had its own
idea of it. These tests hold the door to every stop the installed SDKs declare.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from types import SimpleNamespace
from typing import Any, get_args
from unittest.mock import MagicMock

import pytest
from anthropic.types import StopReason
from anthropic.types.beta import BetaStopReason
from google.genai.types import FinishReason
from langchain_core.messages import AIMessage, AIMessageChunk
from openai.types.chat.chat_completion import Choice
from structlog.testing import capture_logs

from src.infrastructure.llm import answer_text
from src.infrastructure.llm.answer_text import (
    NoFinishedAnswer,
    answered_text,
    parsable_text,
    required_answer,
    streamed_answer,
    unanswered_reason,
)
from src.infrastructure.llm.output_truncation import unknown_stop
from tests.helpers.model_answers import REASONING
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit

#: The same words, as each stop below leaves them behind.
_HALF = "The meeting is on Thursday at"


def _reply(content: str | list[Any] = _HALF, /, **metadata: Any) -> AIMessage:
    return AIMessage(content=content, response_metadata=metadata)


class TestTheWordsOfAFinishedAnswer:
    @pytest.mark.parametrize(
        "metadata",
        [
            {"finish_reason": "stop"},
            {"finish_reason": "STOP"},
            {"stop_reason": "end_turn"},
            {"stop_reason": "stop_sequence"},
            {"done_reason": "stop"},
            {"status": "completed"},
            {},
        ],
    )
    def test_they_are_handed_over_as_written(self, metadata: dict[str, Any]) -> None:
        reply = _reply(" Bring an umbrella.\n", **metadata)

        assert answered_text(reply) == " Bring an umbrella.\n"
        assert unanswered_reason(reply) is None

    def test_an_answer_in_blocks_is_its_words_never_its_blocks(self) -> None:
        """What a model that always thinks returns: ``str(content)`` showed the reader the
        reasoning's signature and the brackets around the sentence."""
        reply = _reply(
            [
                {"type": "thinking", "thinking": "It rains.", "signature": "EqoBCkgIBR"},
                {"type": "text", "text": "Bring "},
                {"type": "text", "text": "an umbrella."},
            ],
            stop_reason="end_turn",
        )

        assert answered_text(reply) == "Bring an umbrella."

    def test_they_are_an_exact_string(self) -> None:
        """LangChain's ``text`` is a ``str`` subclass a provider SDK may serialize into
        nothing (ADR-266)."""
        assert type(answered_text(_reply("Bring an umbrella."))) is str

    @pytest.mark.parametrize(
        "double", [SimpleNamespace(text="Bring an umbrella."), MagicMock(text="Bring an umbrella.")]
    )
    def test_an_answer_that_says_nothing_of_its_end_is_read(self, double: Any) -> None:
        """Doubt never invents a refusal: only the provider's own verdict withholds."""
        assert answered_text(double) == "Bring an umbrella."


class TestWhatIsNoAnswer:
    @pytest.mark.parametrize(
        ("reply", "reason"),
        [
            (_reply(stop_reason="refusal"), "refusal"),
            (
                _reply(stop_reason="refusal", stop_details={"category": "reasoning_extraction"}),
                "reasoning_extraction",
            ),
            (_reply(finish_reason="content_filter"), "content_filter"),
            (_reply(finish_reason="RECITATION"), "content_filter"),
            (_reply(finish_reason="SAFETY"), "safety"),
            (_reply([{"type": "refusal", "refusal": "I can't help."}]), "refusal"),
            (_reply(finish_reason="length"), "truncated"),
            (_reply(stop_reason="max_tokens"), "truncated"),
            (_reply(stop_reason="model_context_window_exceeded"), "truncated"),
            (_reply(finish_reason="insufficient_system_resource"), "truncated"),
            (_reply(stop_reason="pause_turn"), "paused"),
            (_reply(stop_reason="schema_enforcement_failed"), "schema_unmatched"),
            (_reply(""), "empty"),
            (_reply(" \n", stop_reason="end_turn"), "empty"),
            (_reply([{"type": "thinking", "thinking": "Hm."}], stop_reason="end_turn"), "empty"),
            (_reply([], stop_reason="end_turn"), "empty"),
        ],
    )
    def test_it_hands_over_nothing_and_says_why(self, reply: AIMessage, reason: str) -> None:
        assert answered_text(reply) == ""
        assert unanswered_reason(reply) == reason

    def test_a_declined_answer_without_a_word_is_declined_not_empty(self) -> None:
        """The log names what to repair: the prompt, never the output budget."""
        assert unanswered_reason(_reply("", stop_reason="refusal")) == "refusal"

    def test_nothing_at_all_is_empty(self) -> None:
        assert answered_text(None) == ""
        assert unanswered_reason(None) == "empty"


class TestACallerThatFailsByAnException:
    def test_is_handed_the_words(self) -> None:
        assert required_answer(_reply(" Bring an umbrella.\n")) == " Bring an umbrella.\n"

    @pytest.mark.parametrize(
        ("reply", "reason"),
        [
            (_reply(stop_reason="refusal"), "refusal"),
            (_reply(finish_reason="length"), "truncated"),
            (_reply(""), "empty"),
        ],
    )
    def test_is_told_why_there_are_none(self, reply: AIMessage, reason: str) -> None:
        """A ``ValueError``: what these callers already treat as a failed generation. Its
        message is the reason alone, so a log line may carry it (ADR-317)."""
        with pytest.raises(ValueError, match=f"^no finished answer: {reason}$") as raised:
            required_answer(reply)
        assert isinstance(raised.value, NoFinishedAnswer)


class TestAReaderThatParsesTheWordsItself:
    """A JSON the model writes by hand: a strict parse says whether it is whole."""

    @pytest.fixture(autouse=True)
    def _fresh_logger(self) -> Iterator[None]:
        yield from fresh_module_logger(answer_text)

    def test_is_handed_the_words_as_an_exact_string(self) -> None:
        words = parsable_text(
            _reply([REASONING, {"type": "text", "text": '{"a": 1}'}], stop_reason="end_turn")
        )

        assert (words, type(words)) == ('{"a": 1}', str)

    @pytest.mark.parametrize(
        "stop",
        [
            {"stop_reason": "max_tokens"},
            {"finish_reason": "length"},
            {"finish_reason": "MAX_TOKENS"},
            {"stop_reason": "pause_turn"},
        ],
    )
    def test_is_handed_what_was_written_before_a_cut(self, stop: dict[str, Any]) -> None:
        """A whole answer at the edge of its budget is an answer (ADR-275); the parse
        refuses the others."""
        assert parsable_text(_reply('{"a": 1}', **stop)) == '{"a": 1}'

    @pytest.mark.parametrize(
        ("stop", "reason"),
        [
            ({"stop_reason": "refusal"}, "refusal"),
            ({"finish_reason": "content_filter"}, "content_filter"),
            ({"finish_reason": "SAFETY"}, "safety"),
            ({"stop_reason": "schema_enforcement_failed"}, "schema_unmatched"),
        ],
    )
    def test_is_handed_nothing_its_provider_does_not_stand_by(
        self, stop: dict[str, Any], reason: str
    ) -> None:
        """However well it parses. The log says why: the reader's own line will only say
        that there was nothing to read."""
        with capture_logs() as lines:
            assert parsable_text(_reply('{"a": 1}', **stop)) == ""

        assert lines == [
            {"event": "model_answer_discarded", "log_level": "warning", "reason": reason}
        ]

    @pytest.mark.parametrize("reply", [None, _reply(""), _reply([REASONING])])
    def test_is_handed_nothing_when_there_is_nothing(self, reply: AIMessage | None) -> None:
        with capture_logs() as lines:
            assert parsable_text(reply) == ""

        assert lines == []


class TestAnAnswerShownAsItIsWritten:
    """Its words leave before its end is known: what the end says is raised, never lost."""

    @staticmethod
    async def _read(
        *chunks: AIMessageChunk, error: Exception | None = None
    ) -> tuple[list[str], str | None]:
        """What was handed over, then what the stream raised once it had ended."""

        async def stream() -> AsyncIterator[AIMessageChunk]:
            for chunk in chunks:
                yield chunk
            if error is not None:
                raise error

        handed: list[str] = []
        try:
            async for words in streamed_answer(stream()):
                handed.append(words)
        except Exception as raised:
            return handed, f"{type(raised).__name__}: {raised}"
        return handed, None

    async def test_its_words_come_one_by_one_and_nothing_else_does(self) -> None:
        handed, raised = await self._read(
            AIMessageChunk([REASONING]),
            AIMessageChunk(" Bring "),
            AIMessageChunk(""),
            AIMessageChunk([{"type": "text", "text": "an umbrella.\n"}]),
            AIMessageChunk("", response_metadata={"stop_reason": "end_turn"}),
        )

        assert handed == [" Bring ", "an umbrella.\n"]
        assert {type(words) for words in handed} == {str}
        assert raised is None

    @pytest.mark.parametrize(
        ("stop", "reason"),
        [
            ({"stop_reason": "refusal"}, "refusal"),
            ({"finish_reason": "length"}, "truncated"),
            ({"finish_reason": "SAFETY"}, "safety"),
            ({"stop_reason": "pause_turn"}, "paused"),
        ],
    )
    async def test_one_its_provider_stopped_says_so_after_its_words(
        self, stop: dict[str, Any], reason: str
    ) -> None:
        """The verdict has a chunk of its own, and the count of the tokens may follow it."""
        handed, raised = await self._read(
            AIMessageChunk(_HALF),
            AIMessageChunk("", response_metadata=stop),
            AIMessageChunk(""),
        )

        assert handed == [_HALF]
        assert raised == f"NoFinishedAnswer: no finished answer: {reason}"

    async def test_one_that_ended_on_a_word_nobody_knows_is_no_finished_answer(self) -> None:
        handed, raised = await self._read(
            AIMessageChunk(_HALF),
            AIMessageChunk("", response_metadata={"finish_reason": "tidal_pause"}),
            AIMessageChunk(""),
        )

        assert handed == [_HALF]
        assert raised == "NoFinishedAnswer: no finished answer: truncated"

    async def test_its_end_is_what_the_last_chunk_that_names_one_says(self) -> None:
        """A frame may say « not finished yet » in a word of its own: that is no end."""
        handed, raised = await self._read(
            AIMessageChunk("The meeting ", response_metadata={"finish_reason": "null"}),
            AIMessageChunk("is on Thursday.", response_metadata={"finish_reason": "null"}),
            AIMessageChunk("", response_metadata={"finish_reason": "stop"}),
            AIMessageChunk(""),
        )

        assert handed == ["The meeting ", "is on Thursday."]
        assert raised is None

    async def test_a_refusal_holds_whatever_chunk_says_it(self) -> None:
        """OpenAI declines in a chunk of its own, and ends on an ordinary « stop »."""
        handed, raised = await self._read(
            AIMessageChunk("", additional_kwargs={"refusal": "I can't help with that."}),
            AIMessageChunk("", response_metadata={"finish_reason": "stop"}),
        )

        assert handed == []
        assert raised == "NoFinishedAnswer: no finished answer: refusal"

    @pytest.mark.parametrize(
        ("chunks", "reason"),
        [
            ([], "empty"),
            ([AIMessageChunk([REASONING])], "empty"),
            ([AIMessageChunk(" "), AIMessageChunk("\n")], "empty"),
            ([AIMessageChunk("", response_metadata={"stop_reason": "refusal"})], "refusal"),
        ],
        ids=["nothing", "reasoning-alone", "blanks", "declined"],
    )
    async def test_one_without_a_word_is_no_answer(
        self, chunks: list[AIMessageChunk], reason: str
    ) -> None:
        handed, raised = await self._read(*chunks)

        assert not "".join(handed).strip()
        assert raised == f"NoFinishedAnswer: no finished answer: {reason}"

    async def test_a_call_that_fails_raises_its_own_error(self) -> None:
        handed, raised = await self._read(AIMessageChunk(_HALF), error=RuntimeError("down"))

        assert (handed, raised) == ([_HALF], "RuntimeError: down")


class TestEveryStopTheSdksDeclareIsSorted:
    """An SDK that brings a new stop fails here until someone says whether the text before
    it is an answer (``test_output_truncation`` asks the same of the cuts alone)."""

    @pytest.mark.parametrize(
        ("field", "declared", "finished"),
        [
            (
                "stop_reason",
                (*get_args(StopReason), *get_args(BetaStopReason)),
                {
                    "end_turn",
                    "stop_sequence",
                    "tool_use",  # a call: whoever offers tools reads ``tool_calls``
                    "compaction",  # no request of LIA asks for one
                },
            ),
            (
                "finish_reason",
                get_args(Choice.model_fields["finish_reason"].annotation),
                {"stop", "tool_calls", "function_call"},
            ),
            (
                "finish_reason",
                tuple(FinishReason.__members__),
                {
                    "FINISH_REASON_UNSPECIFIED",
                    "STOP",
                    # « All other reasons »: Google does not say whether the text is whole.
                    "OTHER",
                    # A call that failed: whoever offers tools reads ``tool_calls``.
                    "MALFORMED_FUNCTION_CALL",
                    "UNEXPECTED_TOOL_CALL",
                    "TOO_MANY_TOOL_CALLS",
                    # A picture that was not drawn: no text answer asks for one.
                    "NO_IMAGE",
                    "IMAGE_OTHER",
                },
            ),
        ],
        ids=["anthropic", "openai", "google"],
    )
    def test_no_declared_stop_is_unknown(
        self, field: str, declared: tuple[str, ...], finished: set[str]
    ) -> None:
        withheld = {word for word in declared if unanswered_reason(_reply(**{field: word}))}

        # A word nobody sorted is withheld too (ADR-275 amendment 2026-12-23): it must be
        # sorted in ``output_truncation`` before this list means anything.
        assert [word for word in declared if unknown_stop(_reply(**{field: word}))] == []
        assert withheld, "every one of these SDKs names at least one"
        assert not withheld & finished, "a stop is an answer or it is not"
        assert set(declared) == withheld | (finished & set(declared))
        assert finished <= set(declared), "a stop no SDK declares any more is removed here"

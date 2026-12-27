"""A stream that closes before its provider said how it ended is no answer (ADR-221).

A provider, or anything between it and LIA, can close a stream cleanly in the middle of
an answer: no error, no end frame. LangChain then hands over what arrived as a complete
message, and nothing downstream can tell: the words reach the person as the whole answer.
langchain-core 1.9.3 raises ``IncompleteStreamError`` for it on a model that requires a
finish signal, and no integration LIA installs requires one by itself.

So the factory requires it of every family whose streams name their end in a field
LangChain reads as a finish signal, MEASURED here on the client LIA builds for each one,
on a transport with no network. Two families are declared apart, each with the measured
fact that sets it apart, so that a library that closes the gap fails the test here:
Ollama names its end in ``done_reason`` alone, and a question Gemini blocks comes back
with no candidate, hence no end at all.
"""

from __future__ import annotations

import json
from typing import Final, get_args

import httpx
import pytest
from langchain_core.exceptions import IncompleteStreamError
from langchain_core.messages import BaseMessage, HumanMessage

from src.infrastructure.llm.answer_text import NoFinishedAnswer, streamed_answer
from src.infrastructure.llm.output_refusal import provider_refusal
from src.infrastructure.llm.providers.adapter import (
    STREAMS_NAME_THEIR_END,
    ProviderType,
)
from src.infrastructure.observability.error_taxonomy import classify_llm_error
from tests.helpers.provider_wire import End, Wire, _client, _connect, provider_answering

pytestmark = pytest.mark.unit

#: One model of each provider LIA serves.
_MODELS: Final[dict[ProviderType, str]] = {
    "openai": "gpt-4.1-mini",
    "anthropic": "claude-haiku-4-5",
    "deepseek": "deepseek-chat",
    "gemini": "gemini-2.5-flash",
    "ollama": "qwen3:4b",
    "perplexity": "sonar",
    "qwen": "qwen-plus",
}
_WORDS: Final = "The meeting is on Thursday at ten."
_QUESTION: Final[list[BaseMessage]] = [HumanMessage(content="When is the meeting?")]
#: What langchain-core reads as a finish signal (``BaseChatModel.require_finish_signal``).
_LANGCHAIN_FINISH_FIELDS: Final = ("finish_reason", "normalized_finish_reason", "finish_state")
_SIGNALLED: Final = tuple(name for name, named in STREAMS_NAME_THEIR_END.items() if named)
_UNSIGNALLED: Final = tuple(name for name, named in STREAMS_NAME_THEIR_END.items() if not named)


def test_every_provider_is_declared_and_asked_here() -> None:
    assert set(STREAMS_NAME_THEIR_END) == set(get_args(ProviderType)) == set(_MODELS)
    assert set(_UNSIGNALLED) == {"gemini", "ollama"}, "each one has its measured reason below"


async def _shown(provider: ProviderType, end: End) -> tuple[str, BaseException | None]:
    """The words a streamed call handed over, and what it raised once the stream ended."""
    handed: list[str] = []
    wire = Wire(_WORDS, end)
    async with provider_answering(provider, _MODELS[provider], wire, streaming=True) as asked:
        try:
            async for words in streamed_answer(asked.llm.astream(_QUESTION)):
                handed.append(words)
        except Exception as error:  # noqa: BLE001 - what the call raised is the measurement
            return "".join(handed), error
    return "".join(handed), None


async def _added_up(provider: ProviderType, end: End) -> BaseMessage | BaseException:
    """What ``ainvoke`` hands back when the client streams by itself, or what it raised."""
    wire = Wire(_WORDS, end)
    async with provider_answering(provider, _MODELS[provider], wire, streaming=True) as asked:
        try:
            return await asked.llm.ainvoke(_QUESTION)
        except Exception as error:  # noqa: BLE001 - what the call raised is the measurement
            return error


class TestTheFactoryRequiresTheSignalWhereItIsNamed:
    @pytest.mark.parametrize("provider", _SIGNALLED)
    @pytest.mark.parametrize("streams", [True, False])
    def test_a_family_that_names_its_end_is_required_it(
        self, provider: ProviderType, streams: bool
    ) -> None:
        assert _client(provider, _MODELS[provider], streams, ()).require_finish_signal is True

    @pytest.mark.parametrize("provider", _UNSIGNALLED)
    def test_a_family_that_does_not_is_left_as_its_library_builds_it(
        self, provider: ProviderType
    ) -> None:
        assert not _client(provider, _MODELS[provider], True, ()).require_finish_signal

    @pytest.mark.parametrize("provider", _SIGNALLED)
    def test_what_an_operator_wrote_for_a_slot_stands(self, provider: ProviderType) -> None:
        """A compatible server that names no end is exempted in the slot's own settings."""
        exempted = (("provider_config", json.dumps({"require_finish_signal": False})),)

        assert _client(provider, _MODELS[provider], True, exempted).require_finish_signal is False


@pytest.mark.parametrize("provider", list(_MODELS))
async def test_a_finished_stream_is_handed_over_whole(provider: ProviderType) -> None:
    """Requiring the signal refuses no stream that ended as its provider ends them."""
    assert await _shown(provider, "finished") == (_WORDS, None)
    added_up = await _added_up(provider, "finished")
    assert isinstance(added_up, BaseMessage), added_up
    assert added_up.text == _WORDS


class TestAStreamThatDrops:
    """What arrived is no answer: the call fails as the provider's, and is asked once."""

    @pytest.mark.parametrize("provider", _SIGNALLED)
    async def test_it_is_raised_once_its_words_were_shown(self, provider: ProviderType) -> None:
        words, raised = await _shown(provider, "dropped")

        assert words == _WORDS, "what arrived was shown before the end was known"
        assert isinstance(raised, IncompleteStreamError), raised
        assert classify_llm_error(raised) == "api_error"

    @pytest.mark.parametrize("provider", _SIGNALLED)
    async def test_it_is_never_added_up_into_an_answer(self, provider: ProviderType) -> None:
        raised = await _added_up(provider, "dropped")

        assert isinstance(raised, IncompleteStreamError), raised
        assert raised.raw_message is not None and raised.raw_message.text == _WORDS

    @pytest.mark.parametrize("provider", _SIGNALLED)
    async def test_it_was_asked_once(self, provider: ProviderType) -> None:
        """A stream is never sent again once its first byte arrived (ADR-221)."""
        wire = Wire(_WORDS, "dropped")
        async with provider_answering(provider, _MODELS[provider], wire, streaming=True) as asked:
            with pytest.raises(IncompleteStreamError):
                await asked.llm.ainvoke(_QUESTION)

        assert len(asked.requests) == 1

    @pytest.mark.parametrize("provider", _UNSIGNALLED)
    async def test_a_family_declared_apart_still_hands_it_over(
        self, provider: ProviderType
    ) -> None:
        """The gap that stays open, said: what arrived reads as the answer, as before."""
        assert await _shown(provider, "dropped") == (_WORDS, None)


class TestWhyTwoFamiliesAreDeclaredApart:
    """Each fact below is what keeps a family out. The day its library closes the gap, the
    test fails, and the family can be required the signal like the others."""

    async def test_ollama_names_its_end_in_a_field_langchain_does_not_read(self) -> None:
        wire = Wire(_WORDS, "finished")
        async with provider_answering("ollama", _MODELS["ollama"], wire, streaming=True) as asked:
            chunks = [chunk async for chunk in asked.llm.astream(_QUESTION)]

        assert "".join(chunk.text for chunk in chunks) == _WORDS
        assert not any(
            chunk.response_metadata.get(key) for chunk in chunks for key in _LANGCHAIN_FINISH_FIELDS
        )
        assert any(chunk.response_metadata.get("done_reason") == "stop" for chunk in chunks)

    @staticmethod
    def _gemini_blocks_the_question(request: httpx.Request) -> httpx.Response:
        """No candidate: the feedback on the prompt is the whole answer (Gemini's reference)."""
        blocked = {
            "promptFeedback": {"blockReason": "SAFETY"},
            "usageMetadata": {"promptTokenCount": 9, "totalTokenCount": 9},
            "modelVersion": "m",
        }
        assert "streamGenerateContent" in request.url.path, "this proof is about a stream"
        content = f"data: {json.dumps(blocked)}\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

    async def test_a_question_gemini_blocks_is_a_refusal_that_names_no_end(self) -> None:
        llm = _client("gemini", _MODELS["gemini"], True, ())
        transport = httpx.MockTransport(self._gemini_blocks_the_question)
        async with httpx.AsyncClient(transport=transport) as http:
            _connect("gemini", llm, http)
            chunks = [chunk async for chunk in llm.astream(_QUESTION)]
            with pytest.raises(NoFinishedAnswer, match="safety"):
                async for _words in streamed_answer(llm.astream(_QUESTION)):
                    pass
            reply = await llm.ainvoke(_QUESTION)

        assert provider_refusal(reply) == "safety", "said as the refusal it is, as before"
        assert not any(
            chunk.response_metadata.get(key) for chunk in chunks for key in _LANGCHAIN_FINISH_FIELDS
        )

    async def test_required_of_gemini_the_signal_would_turn_that_refusal_into_a_failure(
        self,
    ) -> None:
        required = _client("gemini", _MODELS["gemini"], True, ()).model_copy(
            update={"require_finish_signal": True}
        )
        transport = httpx.MockTransport(self._gemini_blocks_the_question)
        async with httpx.AsyncClient(transport=transport) as http:
            _connect("gemini", required, http)
            with pytest.raises(IncompleteStreamError) as lost:
                await required.ainvoke(_QUESTION)

        assert classify_llm_error(lost.value) == "api_error"

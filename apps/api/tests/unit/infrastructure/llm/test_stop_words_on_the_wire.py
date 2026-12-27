"""How an answer ended, read on the client LIA builds for each provider.

ADR-275 amendment 2026-12-23. A stop word LIA does not know ends no answer, so two facts
must hold on the real adapters, whose bytes a hand-built message skips: a FINISHED answer
of every provider ends on a word LIA knows, in one piece and once a stream's chunks are
added up (LangChain concatenates a word two chunks repeat); and a word a provider adds
tomorrow withholds the answer through every one of them.
"""

from __future__ import annotations

from typing import Final, get_args

import pytest
from langchain_core.messages import BaseMessage, HumanMessage

from src.infrastructure.llm.answer_text import (
    NoFinishedAnswer,
    answered_text,
    streamed_answer,
    unanswered_reason,
)
from src.infrastructure.llm.output_truncation import (
    is_generation_interrupted,
    is_output_truncated,
    names_an_end,
    unknown_stop,
)
from src.infrastructure.llm.providers.adapter import ProviderType
from tests.helpers.provider_wire import End, Wire, provider_answering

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

_every_client = pytest.mark.parametrize(
    ("provider", "streams"),
    [
        pytest.param(provider, streams, id=f"{provider}-{'stream' if streams else 'one-piece'}")
        for provider in _MODELS
        for streams in (False, True)
    ],
)


def test_every_provider_is_asked_here() -> None:
    assert set(_MODELS) == set(get_args(ProviderType))


async def _reply(provider: ProviderType, end: End, *, streams: bool) -> BaseMessage:
    """What ``ainvoke`` hands back: one answer, or the chunks of a stream added up."""
    wire = Wire(_WORDS, end)
    async with provider_answering(provider, _MODELS[provider], wire, streaming=streams) as asked:
        return await asked.llm.ainvoke(_QUESTION)


@_every_client
async def test_a_finished_answer_ends_on_a_word_lia_knows(
    provider: ProviderType, streams: bool
) -> None:
    reply = await _reply(provider, "finished", streams=streams)

    assert names_an_end(reply), "every provider says how its answer ended"
    assert unknown_stop(reply) is None
    assert unanswered_reason(reply) is None
    assert answered_text(reply) == _WORDS


@_every_client
async def test_a_cut_answer_is_still_read_as_a_cut(provider: ProviderType, streams: bool) -> None:
    reply = await _reply(provider, "cut", streams=streams)

    assert is_output_truncated(reply)
    assert not is_generation_interrupted(reply), "a limit of the request, no interruption"
    assert unknown_stop(reply) is None


@_every_client
async def test_an_answer_that_ended_on_a_word_nobody_knows_is_withheld(
    provider: ProviderType, streams: bool
) -> None:
    reply = await _reply(provider, "unknown", streams=streams)

    assert unknown_stop(reply) is not None
    assert is_generation_interrupted(reply)
    assert unanswered_reason(reply) == "truncated"
    assert answered_text(reply) == ""


@pytest.mark.parametrize("provider", list(_MODELS))
@pytest.mark.parametrize(
    ("end", "raised"),
    [("finished", None), ("cut", "truncated"), ("unknown", "truncated")],
)
async def test_an_answer_shown_as_it_comes_is_judged_on_its_end(
    provider: ProviderType, end: End, raised: str | None
) -> None:
    """Its words are on the screen before its end is known: the end is raised after them."""
    handed: list[str] = []
    said: str | None = None
    wire = Wire(_WORDS, end)
    async with provider_answering(provider, _MODELS[provider], wire, streaming=True) as asked:
        try:
            async for words in streamed_answer(asked.llm.astream(_QUESTION)):
                handed.append(words)
        except NoFinishedAnswer as error:
            said = str(error)

    assert "".join(handed) == _WORDS
    assert said == (None if raised is None else f"no finished answer: {raised}")

"""No door of the structured output hands over an answer its provider cut or declined.

ADR-275 amendment 2026-12-22. The verdict was read at every door, and yet six declined answers
of six and four cut ones of four came back as valid objects, because each door first trusted
what had already been parsed: an answer declined after it was written, or one LangChain had
closed itself. A half-written « APPROVE, because it is le » read as an approval.

These tests hold every provider LIA serves, on the client LIA builds for it and in every way it
can be asked, to the same facts: a finished answer is read from one request; one its provider
cut or declined is refused, however whole it looks, and never bought a second time; a whole one
is kept, even when the budget ended right after it. Each is counted once.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import product
from types import MappingProxyType
from typing import Any, Final, get_args
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from src.infrastructure.llm import structured_output
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.providers.adapter import ProviderType
from src.infrastructure.llm.structured_output import (
    StructuredOutputDeclinedError,
    StructuredOutputError,
    StructuredOutputTruncatedError,
    get_structured_output,
    get_structured_output_with_retry,
)
from src.infrastructure.observability.metrics_errors import llm_structured_output_outcomes_total
from tests.helpers.provider_wire import End, Wire, declares_refusals, provider_answering

pytestmark = pytest.mark.unit


class _Compiled(OutputSchema):
    """A schema every provider that compiles one accepts."""

    decision: str = Field(description="The decision.")
    reason: str = Field(default="", description="Why.")


class _Declared(OutputSchema):
    """Open keys: declared to a permissive decoder, never compiled."""

    decision: str = Field(description="The decision.")
    reason: str = Field(default="", description="Why.")
    labels: dict[str, str] = Field(default_factory=dict, description="Free labels.")


@dataclass(frozen=True)
class _Client:
    """One family of client, and one way of asking it: the thinking changes the door."""

    provider: ProviderType
    model: str
    slot: Mapping[str, Any] = MappingProxyType({})


@dataclass(frozen=True)
class _Way:
    """How the answer reaches the door.

    Attributes:
        streams: The client streams by itself, as the factory asks of the slots whose words
            are shown as they come.
    """

    streams: bool


@dataclass(frozen=True)
class _Asked:
    """What the door answered, the requests it sent, and what it counted."""

    answer: BaseModel | StructuredOutputError
    requests: list[dict[str, Any]]
    counted: dict[str, float]


_LOW: Final = MappingProxyType({"reasoning_effort": "low"})
_CLIENTS: Final = (
    _Client("openai", "gpt-4.1-mini"),
    _Client("anthropic", "claude-haiku-4-5"),
    _Client("anthropic", "claude-haiku-5-5", _LOW),
    _Client("anthropic", "claude-opus-5-6", _LOW),
    _Client("deepseek", "deepseek-chat"),
    _Client("deepseek", "deepseek-flash", _LOW),
    _Client("gemini", "gemini-2.5-flash"),
    _Client("ollama", "qwen3:4b"),
    _Client("perplexity", "sonar"),
    _Client("qwen", "qwen-plus"),
)
#: The clients whose provider has a word for an answer it declined.
_CAN_DECLINE: Final = tuple(client for client in _CLIENTS if declares_refusals(client.provider))
#: The clients whose provider sends a call's arguments as the text the model wrote.
_SEND_CALLS_AS_TEXT: Final = (_CLIENTS[0], _CLIENTS[4])
#: The clients that answer in text whatever the schema: compiled into a grammar, or prompted.
_ANSWER_IN_TEXT: Final = (_CLIENTS[5], _CLIENTS[7], _CLIENTS[8])
_WAYS: Final = MappingProxyType(
    {
        "in_one_piece": _Way(streams=False),
        "streaming_client": _Way(streams=True),
    }
)
_WHOLE: Final = '{"decision": "APPROVE", "reason": "it is legitimate"}'
_HALF: Final = '{"decision": "APPROVE", "reason": "it is le'
_MISSPELT: Final = '{"decision": "APPROVE", "reason": legitimate, "labels": {"urgent": "no"}}'
_ON_TWO_LINES: Final = '{"decision": "APPROVE", "reason": "it is\nlegitimate"}'


def _cases(
    clients: tuple[_Client, ...], schemas: tuple[type[BaseModel], ...]
) -> pytest.MarkDecorator:
    return pytest.mark.parametrize(
        ("client", "schema", "way"),
        [
            pytest.param(client, schema, way, id=f"{client.model}-{schema.__name__}-{name}")
            for client, schema, (name, way) in product(clients, schemas, _WAYS.items())
        ],
    )


_every_case = _cases(_CLIENTS, (_Compiled, _Declared))


def _counts(client: _Client, schema: type[BaseModel]) -> dict[str, float]:
    return {
        sample.labels["outcome"]: sample.value
        for metric in llm_structured_output_outcomes_total.collect()
        for sample in metric.samples
        if sample.name.endswith("_total")
        and (sample.labels["provider"], sample.labels["schema"])
        == (client.provider, schema.__name__)
    }


async def _ask(client: _Client, schema: type[BaseModel], way: _Way, wire: Wire) -> _Asked:
    before = _counts(client, schema)
    async with provider_answering(
        client.provider, client.model, wire, streaming=way.streams, **client.slot
    ) as exchange:
        with patch.object(structured_output, "enforce_usage_limit", AsyncMock()):
            try:
                answer: BaseModel | StructuredOutputError = await get_structured_output(
                    exchange.llm,
                    [HumanMessage(content="Decide.")],
                    schema,
                    provider=client.provider,
                )
            except StructuredOutputError as error:
                answer = error
    counted = {
        outcome: value - before.get(outcome, 0)
        for outcome, value in _counts(client, schema).items()
        if value != before.get(outcome, 0)
    }
    return _Asked(answer, exchange.requests, counted)


def test_every_provider_is_asked_here() -> None:
    assert {client.provider for client in _CLIENTS} == set(get_args(ProviderType))
    assert {client.provider for client in _CLIENTS if client not in _CAN_DECLINE} == {"ollama"}


@_every_case
async def test_a_finished_answer_is_read_from_one_request(
    client: _Client, schema: type[BaseModel], way: _Way
) -> None:
    asked = await _ask(client, schema, way, Wire(_WHOLE, "finished"))

    assert asked.answer == schema(decision="APPROVE", reason="it is legitimate")
    assert len(asked.requests) == 1
    assert asked.counted == {"parsed": 1}


@_every_case
async def test_a_cut_answer_is_refused_and_never_bought_twice(
    client: _Client, schema: type[BaseModel], way: _Way
) -> None:
    asked = await _ask(client, schema, way, Wire(_HALF, "cut"))

    assert isinstance(asked.answer, StructuredOutputTruncatedError), asked.answer
    assert len(asked.requests) == 1
    assert asked.counted == {"truncated": 1}


@_cases(_CAN_DECLINE, (_Compiled, _Declared))
@pytest.mark.parametrize("written", [_WHOLE, _HALF], ids=["whole", "half"])
async def test_a_declined_answer_is_refused_however_whole_it_looks(
    client: _Client, schema: type[BaseModel], way: _Way, written: str
) -> None:
    asked = await _ask(client, schema, way, Wire(written, "declined"))

    assert isinstance(asked.answer, StructuredOutputDeclinedError), asked.answer
    assert "provider declared refusal" in str(asked.answer)
    assert len(asked.requests) == 1
    assert asked.counted == {"rejected": 1}


@pytest.mark.parametrize(
    ("client", "written", "end", "requests"),
    [
        pytest.param(client, written, end, requests, id=f"{client.model}-{end}")
        for clients, written, end, requests in (
            (_CLIENTS, _HALF, "cut", 1),
            (_CAN_DECLINE, _WHOLE, "declined", 1),
            (_CLIENTS, '{"reason": "no decision"}', "finished", 3),
        )
        for client in clients
    ],
)
async def test_the_retry_wrapper_asks_again_only_for_an_answer_the_model_finished(
    client: _Client, written: str, end: End, requests: int
) -> None:
    """« Sending the same request to the same model usually returns another refusal » (Claude)."""
    async with provider_answering(
        client.provider, client.model, Wire(written, end), **client.slot
    ) as exchange:
        with (
            patch.object(structured_output, "enforce_usage_limit", AsyncMock()),
            pytest.raises(StructuredOutputError),
        ):
            await get_structured_output_with_retry(
                exchange.llm,
                [HumanMessage(content="Decide.")],
                _Compiled,
                provider=client.provider,
                max_retries=3,
            )

    assert len(exchange.requests) == requests


@_every_case
async def test_an_answer_stopped_short_on_a_word_nobody_knows_is_refused_unrepaired(
    client: _Client, schema: type[BaseModel], way: _Way
) -> None:
    """An end said in a word LIA does not know is an interruption (amendment 2026-12-23)."""
    asked = await _ask(client, schema, way, Wire(_HALF, "unknown"))

    assert isinstance(asked.answer, StructuredOutputError), asked.answer
    assert not isinstance(
        asked.answer, StructuredOutputTruncatedError | StructuredOutputDeclinedError
    ), "no limit of the request is to blame, and nobody declined"
    assert "interrupted" in str(asked.answer)
    assert len(asked.requests) == 1
    assert asked.counted == {"truncated": 1}


@_every_case
async def test_a_whole_answer_that_ended_on_a_word_nobody_knows_is_kept(
    client: _Client, schema: type[BaseModel], way: _Way
) -> None:
    """Read to its end and valid, it is finished whatever its provider calls its end: all
    but a call of Claude's, which its API hands back closed whatever ended the reply."""
    asked = await _ask(client, schema, way, Wire(_WHOLE, "unknown"))

    if client.provider == "anthropic" and asked.requests[0].get("tools"):
        assert isinstance(asked.answer, StructuredOutputError), asked.answer
        assert not isinstance(asked.answer, StructuredOutputTruncatedError)
        assert asked.counted == {"truncated": 1}
    else:
        assert asked.answer == schema(decision="APPROVE", reason="it is legitimate")
        assert asked.counted == {"parsed": 1}
    assert len(asked.requests) == 1


@pytest.mark.parametrize("client", _CLIENTS, ids=lambda client: client.model)
async def test_the_retry_wrapper_asks_again_after_an_end_nobody_knows(client: _Client) -> None:
    """Nothing says the same request meets the same end: it is asked again, within its bound."""
    async with provider_answering(
        client.provider, client.model, Wire(_HALF, "unknown"), **client.slot
    ) as exchange:
        with (
            patch.object(structured_output, "enforce_usage_limit", AsyncMock()),
            pytest.raises(StructuredOutputError),
        ):
            await get_structured_output_with_retry(
                exchange.llm,
                [HumanMessage(content="Decide.")],
                _Compiled,
                provider=client.provider,
                max_retries=3,
            )

    assert len(exchange.requests) == 3


@_every_case
async def test_a_whole_answer_at_the_edge_of_the_budget_is_kept(
    client: _Client, schema: type[BaseModel], way: _Way
) -> None:
    """All but a call of Claude's: its API closes a cut one, and nothing tells them apart."""
    asked = await _ask(client, schema, way, Wire(_WHOLE, "cut"))

    if client.provider == "anthropic" and asked.requests[0].get("tools"):
        assert isinstance(asked.answer, StructuredOutputTruncatedError), asked.answer
        assert asked.counted == {"truncated": 1}
    else:
        assert asked.answer == schema(decision="APPROVE", reason="it is legitimate")
        assert asked.counted == {"parsed": 1}
    assert len(asked.requests) == 1


@_cases(_ANSWER_IN_TEXT, (_Compiled, _Declared))
@pytest.mark.parametrize(
    ("written", "outcome"),
    [(_ON_TWO_LINES, "parsed"), (f"```json\n{_ON_TWO_LINES}\n```", "text_rescued")],
    ids=["bare", "fenced"],
)
async def test_a_line_break_written_as_it_is_in_a_text_is_read(
    client: _Client, schema: type[BaseModel], way: _Way, written: str, outcome: str
) -> None:
    """The adapters read one in the arguments of a call; LangChain's text parser did here."""
    asked = await _ask(client, schema, way, Wire(written, "finished"))

    assert asked.answer == schema(decision="APPROVE", reason="it is\nlegitimate")
    assert asked.counted == {outcome: 1}


@_cases(_SEND_CALLS_AS_TEXT, (_Declared,))
async def test_a_misspelt_call_is_repaired_whole_in_every_way(
    client: _Client, schema: type[BaseModel], way: _Way
) -> None:
    """LangChain's own reading of a stream drops everything after the bare word."""
    asked = await _ask(client, schema, way, Wire(_MISSPELT, "finished"))

    assert asked.answer == schema(decision="APPROVE", reason="legitimate", labels={"urgent": "no"})
    assert asked.counted == {"invalid_call_repaired": 1}


@pytest.mark.parametrize(
    "client",
    # Ollama's own client reads every answer as a stream and hands one piece over.
    [client for client in _CLIENTS if client.provider != "ollama"],
    ids=lambda client: client.model,
)
async def test_a_client_that_streams_by_itself_is_asked_in_one_piece(client: _Client) -> None:
    """Nobody watches a structure being written: no door asks its provider for a stream."""
    asked = await _ask(client, _Declared, _Way(streams=True), Wire(_WHOLE, "finished"))

    assert isinstance(asked.answer, _Declared), asked.answer
    assert [bool(request.get("stream")) for request in asked.requests] == [False]


@_cases(_SEND_CALLS_AS_TEXT, (_Declared,))
async def test_a_call_left_open_is_refused_even_without_a_verdict(
    client: _Client, schema: type[BaseModel], way: _Way
) -> None:
    asked = await _ask(client, schema, way, Wire(_HALF, "finished"))

    assert isinstance(asked.answer, StructuredOutputError), asked.answer
    assert asked.counted == {"rejected": 1}

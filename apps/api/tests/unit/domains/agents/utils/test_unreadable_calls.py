"""A call whose arguments did not read is answered where it was written (ADR-310, amended).

No loop read ``invalid_tool_calls``: a reply holding one looked finished, and its preamble was
served as the answer. Kept in the thread, the call came back to the provider as one nobody
answered (OpenAI's wire) or not at all (Claude's client drops the message). What each client
makes of the thread is read here on the request it sends.
"""

from __future__ import annotations

import json
from typing import Any, Final

import pytest
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    InvalidToolCall,
    ToolCall,
)
from langchain_core.tools import tool

from src.domains.agents.utils.unreadable_calls import answer_unreadable_calls
from src.infrastructure.llm.providers.adapter import ProviderType
from tests.helpers.provider_wire import Wire, provider_answering

pytestmark = pytest.mark.unit

_WRITTEN: Final = '{"query": Zoé}'
_NOT_RUN: Final = "This tool was NOT executed"


@tool
def lookup(query: str) -> str:
    """Look a fact up."""
    return f"facts about {query}"


def _unread(call_id: str | None = "call_1", name: str | None = "lookup") -> InvalidToolCall:
    return InvalidToolCall(
        type="invalid_tool_call", name=name, args=_WRITTEN, id=call_id, error="Received ..."
    )


def _in_the_thread(reply: AIMessage) -> list[BaseMessage]:
    written, answers = answer_unreadable_calls(reply)
    return [written, *answers]


def test_a_reply_whose_calls_all_read_enters_the_thread_as_it_is() -> None:
    for reply in (
        AIMessage("Two meetings."),
        AIMessage("", tool_calls=[ToolCall(name="lookup", args={"query": "a"}, id="c1")]),
    ):
        written, answers = answer_unreadable_calls(reply)
        assert written is reply and answers == []


def test_an_unreadable_call_becomes_a_call_that_never_ran() -> None:
    usage = {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7}
    reply = AIMessage(
        "I look it up.",
        id="a1",
        invalid_tool_calls=[_unread()],
        usage_metadata=usage,  # type: ignore[arg-type]
        response_metadata={"finish_reason": "tool_calls"},
    )

    written, (answer,) = answer_unreadable_calls(reply)

    assert written.tool_calls == [
        {"name": "lookup", "args": {}, "id": "call_1", "type": "tool_call"}
    ]
    assert written.invalid_tool_calls == []
    assert (written.id, written.content, written.usage_metadata) == ("a1", "I look it up.", usage)
    assert written.response_metadata == reply.response_metadata
    assert (answer.tool_call_id, answer.name, answer.status) == ("call_1", "lookup", "error")
    assert str(answer.content).startswith(_NOT_RUN) and "Zoé" not in str(answer.content)
    assert reply.invalid_tool_calls == [_unread()], "the reply it was given is left alone"


def test_the_calls_that_read_wait_beside_it_unanswered() -> None:
    whole = ToolCall(name="lookup", args={"query": "a"}, id="c1", type="tool_call")
    reply = AIMessage("", tool_calls=[whole], invalid_tool_calls=[_unread(), _unread("call_2")])

    written, answers = answer_unreadable_calls(reply)

    assert written.tool_calls[0] == whole
    assert [call["id"] for call in written.tool_calls] == ["c1", "call_1", "call_2"]
    assert [answer.tool_call_id for answer in answers] == ["call_1", "call_2"]


def test_a_call_with_neither_id_nor_name_is_answered_all_the_same() -> None:
    """The pair is written here, so it can be given the identity the provider did not send."""
    reply = AIMessage("", invalid_tool_calls=[_unread(None, None), _unread(None, None)])

    written, answers = answer_unreadable_calls(reply)

    ids = [call["id"] for call in written.tool_calls]
    assert ids == [answer.tool_call_id for answer in answers]
    assert len(set(ids)) == 2 and all(ids)
    assert all(call["name"] for call in written.tool_calls), "a provider refuses an empty name"


def _sent(request: dict[str, Any]) -> str:
    return json.dumps(request, ensure_ascii=False)


@pytest.mark.parametrize(
    ("provider", "model"),
    [("openai", "gpt-4.1-mini"), ("deepseek", "deepseek-chat"), ("qwen", "qwen-plus")],
)
async def test_a_provider_that_sends_text_reads_its_call_back_answered(
    provider: ProviderType, model: str
) -> None:
    """The whole way: the bytes of the reply, the thread, the bytes of the next request."""
    question = HumanMessage("Who is it?")
    async with provider_answering(provider, model, Wire(_WRITTEN, "finished")) as exchange:
        loop_model = exchange.llm.bind_tools([lookup])
        reply = await loop_model.ainvoke([question])
        assert reply.tool_calls == [] and len(reply.invalid_tool_calls) == 1, "the premise"

        await loop_model.ainvoke([question, *_in_the_thread(reply)])

    sent = _sent(exchange.requests[1])
    assert sent.count('"c1"') == 2, "the call, and what answers it"
    assert _NOT_RUN in sent and "Zoé" not in sent


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("openai", "gpt-4.1-mini"),
        ("anthropic", "claude-haiku-4-5"),
        ("anthropic", "claude-opus-5-6"),
        ("deepseek", "deepseek-chat"),
        ("gemini", "gemini-2.5-flash"),
        ("ollama", "qwen3:4b"),
        ("qwen", "qwen-plus"),
    ],
)
async def test_every_provider_receives_the_call_with_its_answer(
    provider: ProviderType, model: str
) -> None:
    """A thread outlives the model that wrote it: another one reads it on the next turn."""
    thread = [
        HumanMessage("Who is it?"),
        *_in_the_thread(AIMessage("", invalid_tool_calls=[_unread()])),
        HumanMessage("So?"),
    ]
    async with provider_answering(provider, model, Wire('"ok"', "finished")) as exchange:
        await exchange.llm.ainvoke(thread)

    sent = _sent(exchange.requests[0])
    assert '"lookup"' in sent, "no tool is declared here: the name is the call's"
    assert _NOT_RUN in sent and "Zoé" not in sent

"""The calls of one reply, made one after the other in the order the reply made them.

The native agent starts every call of a reply at once. For a loop whose calls are ACTS of
one holder (write a note, then rest), the order is part of what was asked: these tests drive
the real graph and hold it, whatever call another middleware answers without running it.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from langchain.agents.middleware import ToolCallRequest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.types import Command

from src.domains.agents.tools import react_runner
from src.domains.agents.tools.react_runner import ReactSubAgentRunner
from src.domains.agents.tools.react_runner_order import InOrderMiddleware
from tests.helpers.resident_mind import calls, script, words
from tests.helpers.scripted_model import ScriptedChatModel

pytestmark = pytest.mark.unit

_DONE: list[str] = []


@tool
async def act(name: str, seconds: float = 0.0) -> str:
    """Do one thing, taking a while."""
    _DONE.append(f"starts {name}")
    await asyncio.sleep(seconds)
    _DONE.append(f"ends {name}")
    if name == "broken":
        raise RuntimeError("a defect of the act")
    return f"did {name}"


@pytest.fixture(autouse=True)
def nothing_done() -> None:
    _DONE.clear()


async def _run(
    monkeypatch: pytest.MonkeyPatch, reply: AIMessage, *, in_order: bool = True
) -> ScriptedChatModel:
    model = script(reply, words("fini"))
    monkeypatch.setattr(react_runner, "get_llm", lambda _: model)
    monkeypatch.setattr(react_runner, "load_prompt", lambda *_, **__: "Test.")
    monkeypatch.setattr(react_runner, "get_effective_context_window_for_slot", lambda _: 10**6)
    async with asyncio.timeout(10):
        await ReactSubAgentRunner("order_probe", "unused").run(
            task="Go.", tools=[act], prompt_vars={}, in_order=in_order
        )
    return model


def _acts(*made: tuple[str, float]) -> AIMessage:
    return calls(*(("act", {"name": name, "seconds": seconds}) for name, seconds in made))


async def test_each_call_ends_before_the_next_starts_in_the_replys_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The first is the slowest and the last the quickest: together, they would end reversed.
    await _run(monkeypatch, _acts(("un", 0.05), ("deux", 0.02), ("trois", 0.0)))

    assert _DONE == [
        *("starts un", "ends un"),
        *("starts deux", "ends deux"),
        *("starts trois", "ends trois"),
    ]


async def test_a_call_answered_without_running_holds_nothing_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refused arguments, an unknown tool, arguments that do not read: none waits for ever."""
    reply = calls(
        ("act", {"name": "un", "surprise": True}),
        ("nothing_by_that_name", {}),
        ("act", {"name": "deux"}),
    )
    reply.invalid_tool_calls.append(
        {
            "type": "invalid_tool_call",
            "id": "unread",
            "name": "act",
            "args": "{name:",
            "error": "Received JSONDecodeError",
        }
    )

    model = await _run(monkeypatch, reply)

    assert _DONE == ["starts deux", "ends deux"]
    # Every call of the reply is answered, the ones that ran nothing included.
    assert sum(isinstance(message, ToolMessage) for message in model.sent[1]) == 4


async def test_a_call_that_breaks_lets_the_next_one_run() -> None:
    """Whoever answers for the broken call outside: it is over, and the next waits no more."""
    reply = _acts(("broken", 0.0), ("deux", 0.0))
    order = InOrderMiddleware()

    async def make(place: int) -> ToolMessage | Command[str]:
        request = ToolCallRequest(
            tool_call=reply.tool_calls[place], tool=act, state={"messages": [reply]}, runtime=None
        )
        return await order.awrap_tool_call(request, handler)

    async def handler(request: ToolCallRequest) -> ToolMessage | Command[str]:
        done = await act.ainvoke(request.tool_call["args"])
        return ToolMessage(done, tool_call_id=str(request.tool_call["id"]))

    async with asyncio.timeout(5):
        broken, second = await asyncio.gather(make(0), make(1), return_exceptions=True)

    assert isinstance(broken, RuntimeError)
    assert isinstance(second, ToolMessage) and second.content == "did deux"
    assert _DONE == ["starts broken", "ends broken", "starts deux", "ends deux"]


async def test_a_call_its_reply_does_not_hold_waits_for_nothing() -> None:
    """Its place is unknown, and a wait paired by guesswork could last for ever."""
    reply = _acts(("un", 0.0), ("deux", 0.0))

    async def handler(request: ToolCallRequest) -> ToolMessage | Command[str]:
        done = await act.ainvoke(request.tool_call["args"])
        return ToolMessage(done, tool_call_id=str(request.tool_call["id"]))

    stray = ToolCallRequest(
        tool_call={**reply.tool_calls[1], "id": "of another reply"},
        tool=act,
        state={"messages": [reply]},
        runtime=None,
    )
    async with asyncio.timeout(5):
        done = await InOrderMiddleware().awrap_tool_call(stray, handler)

    assert isinstance(done, ToolMessage) and done.content == "did deux"
    assert _DONE == ["starts deux", "ends deux"]


async def test_a_loop_that_did_not_ask_for_it_still_runs_its_calls_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _run(monkeypatch, _acts(("un", 0.05), ("deux", 0.05)), in_order=False)

    assert sorted(_DONE[:2]) == ["starts deux", "starts un"]


async def test_two_replies_do_not_wait_for_one_another(monkeypatch: pytest.MonkeyPatch) -> None:
    model = script(
        _acts(("un", 0.0), ("deux", 0.0)), _acts(("trois", 0.0), ("quatre", 0.0)), words("fini")
    )
    monkeypatch.setattr(react_runner, "get_llm", lambda _: model)
    monkeypatch.setattr(react_runner, "load_prompt", lambda *_, **__: "Test.")
    monkeypatch.setattr(react_runner, "get_effective_context_window_for_slot", lambda _: 10**6)

    async with asyncio.timeout(10):
        await ReactSubAgentRunner("order_probe", "unused").run(
            task="Go.", tools=[act], prompt_vars={}, in_order=True
        )

    ended: list[Any] = [line for line in _DONE if line.startswith("ends")]
    assert ended == ["ends un", "ends deux", "ends trois", "ends quatre"]

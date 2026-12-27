"""A sub-loop's tools, deferred where its slot's model defers them (ADR-404).

``create_agent`` binds the request's tools itself, so a loop hands it the slot's deferred
declaration: every tool declared, none weighing until the model searches it. A reply its
provider paused carries no call and is unfinished: it goes back to the model.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool

from src.core.constants import REACT_RUNNER_PAUSE_RESUMES_MAX
from src.domains.agents.tools.react_runner_deferral import DeferredToolsMiddleware
from src.infrastructure.llm.tool_deferral import ToolGroup, deferral_mechanism

pytestmark = pytest.mark.unit


@tool
def get_weather_tool(city: str) -> str:
    """Read the current weather of a city."""
    return city


_GROUPS = (ToolGroup("weather", "Weather now and later.", ("get_weather_tool",)),)


def _request(*, tools: list[Any], messages: list[Any] | None = None) -> ModelRequest:
    return ModelRequest(
        model=GenericFakeChatModel(messages=iter([])),
        messages=messages or [HumanMessage(content="task")],
        tools=tools,
    )


class _Handler:
    """Answers each call with the next reply, recording what it was asked."""

    def __init__(self, *replies: AIMessage) -> None:
        self._replies = list(replies)
        self.asked: list[ModelRequest] = []

    async def __call__(self, request: ModelRequest) -> ModelResponse[Any]:
        self.asked.append(request)
        return ModelResponse(result=[self._replies.pop(0)])


def _paused(text: str = "") -> AIMessage:
    return AIMessage(content=text, response_metadata={"stop_reason": "pause_turn"})


def _middleware() -> DeferredToolsMiddleware:
    mechanism = deferral_mechanism("anthropic")
    assert mechanism is not None
    return DeferredToolsMiddleware(mechanism, _GROUPS)


async def test_the_model_is_handed_the_deferred_declaration() -> None:
    handler = _Handler(AIMessage(content="done"))

    await _middleware().awrap_model_call(_request(tools=[get_weather_tool]), handler)

    mechanism = deferral_mechanism("anthropic")
    assert mechanism is not None
    assert handler.asked[0].tools == mechanism.specs([get_weather_tool], _GROUPS)


async def test_the_closing_pass_is_left_without_tools() -> None:
    handler = _Handler(AIMessage(content="closing"))
    request = _request(tools=[])

    await _middleware().awrap_model_call(request, handler)

    assert handler.asked[0].tools == []


async def test_a_paused_reply_goes_back_to_the_model_as_it_is() -> None:
    paused = _paused("searching")
    handler = _Handler(paused, AIMessage(content="answer"))

    response = await _middleware().awrap_model_call(_request(tools=[get_weather_tool]), handler)

    assert [m.content for m in response.result] == ["searching", "answer"]
    assert handler.asked[1].messages[-1] is paused


async def test_a_reply_that_keeps_pausing_is_handed_back_after_the_bound() -> None:
    replies = [_paused() for _ in range(REACT_RUNNER_PAUSE_RESUMES_MAX + 2)]
    handler = _Handler(*replies)

    response = await _middleware().awrap_model_call(_request(tools=[get_weather_tool]), handler)

    assert len(handler.asked) == REACT_RUNNER_PAUSE_RESUMES_MAX + 1
    assert len(response.result) == REACT_RUNNER_PAUSE_RESUMES_MAX + 1

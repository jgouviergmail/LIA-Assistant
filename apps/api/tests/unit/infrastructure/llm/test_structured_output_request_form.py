"""Each request carries the form its provider reads (ADR-306 amendment, LS-2 proof 2026-11-25).

A provider that COMPILES the schema into a grammar (OpenAI's strict mode, Claude's native JSON,
Ollama's ``format`` — every ``json_schema`` request of the door) is sent the fixed shape: every
property required, nothing optional left to count. A function DECLARED to a permissive decoder
(every ``function_calling`` request and the auto tool) is sent the schema as Pydantic publishes
it, its defaults saying what may be left out: measured that day, Gemini's function calling
answered five census schemas sent that way and returned MALFORMED_FUNCTION_CALL, nothing
produced, for the same five sent fixed-shape. The answer is read by the class in both.

One native door cannot carry one kind of schema at all: Gemini's function calling and a union of
objects (measured the same day, sixteen calls of sixteen failing in every declared form, four of
four answered by the prompted JSON). Such a schema is asked there as prompt-engineered JSON.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from enum import StrEnum
from typing import Annotated, Any, Literal
from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import httpx
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field, SecretStr

from src.infrastructure.llm import structured_output
from src.infrastructure.llm.native_form import native_door_carries
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.providers.anthropic_hooks import install_claude_hooks
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.llm.structured_output_errors import StructuredOutputError

pytestmark = pytest.mark.unit


class _Answer(OutputSchema):
    """An answer and an optional note."""

    answer: str = Field(description="The answer.")
    note: str = Field(default="", description="An optional note.")


class _Open(OutputSchema):
    """Open keys keep Claude off its native grammar: its tool carries the schema."""

    answer: str = Field(description="The answer.")
    labels: dict[str, str] = Field(default_factory=dict, description="Free labels.")


def _llm_answering(parsed: object, asked: list[tuple[object, dict[str, object]]]) -> MagicMock:
    """A chat model whose structured runnable answers ``parsed``, recording what it was given."""

    def with_structured_output(schema: object, **kwargs: object) -> MagicMock:
        asked.append((schema, kwargs))
        runnable = MagicMock()
        runnable.ainvoke = AsyncMock(
            return_value={"parsed": parsed, "raw": AIMessage(content=""), "parsing_error": None}
        )
        return runnable

    llm = MagicMock()
    llm.model_name = "m"
    llm.with_structured_output.side_effect = with_structured_output
    return llm


async def _ask(llm: Any, provider: str, schema: type[OutputSchema] = _Answer) -> OutputSchema:
    with patch.object(structured_output, "enforce_usage_limit", AsyncMock()):
        return await get_structured_output(
            llm, [HumanMessage(content="Answer.")], schema, provider=provider
        )


async def test_a_declared_function_carries_the_published_form_and_its_answer_is_read() -> None:
    asked: list[tuple[object, dict[str, object]]] = []
    llm = _llm_answering({"answer": "kept"}, asked)

    answer = await _ask(llm, "gemini")

    assert answer == _Answer(answer="kept")
    [(sent, kwargs)] = asked
    assert kwargs.get("method") == "function_calling"
    assert isinstance(sent, dict)
    assert sent["title"] == "_Answer" and sent["required"] == ["answer"]
    assert sent["properties"]["note"]["default"] == ""


async def test_a_grammar_request_carries_the_class_sent_fixed_shape() -> None:
    asked: list[tuple[object, dict[str, object]]] = []
    llm = _llm_answering(_Answer(answer="strict"), asked)

    answer = await _ask(llm, "openai")

    assert answer == _Answer(answer="strict")
    [(sent, kwargs)] = asked
    assert (kwargs.get("method"), kwargs.get("strict")) == ("json_schema", True)
    assert sent is _Answer
    assert _Answer.model_json_schema()["required"] == ["answer", "note"]


async def test_a_declared_answer_that_does_not_validate_is_the_model_s_defect() -> None:
    llm = _llm_answering({"note": "no answer"}, [])

    with pytest.raises(StructuredOutputError):
        await _ask(llm, "gemini")


@asynccontextmanager
async def _claude_tool(
    model: str = "claude-haiku-5-5",
) -> AsyncIterator[tuple[ChatAnthropic, list[dict[str, Any]]]]:
    """A real Claude whose every request is answered by a call of the tool it was given."""
    requests: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        tool = payload["tools"][0]["name"]
        return httpx.Response(
            200,
            json={
                "id": "msg_tool",
                "type": "message",
                "role": "assistant",
                "model": model,
                "content": [
                    {"type": "tool_use", "id": "toolu_1", "name": tool, "input": {"answer": "x"}}
                ],
                "stop_reason": "tool_use",
                "stop_sequence": None,
                "usage": {"input_tokens": 30, "output_tokens": 6},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        async with anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0) as sdk:
            llm = ChatAnthropic(
                model=model, anthropic_api_key=SecretStr("test"), max_tokens=1000, max_retries=0
            )
            llm.__dict__["_async_client"] = sdk
            install_claude_hooks(llm)
            yield llm, requests


async def test_claude_s_tool_declares_what_may_be_left_out() -> None:
    async with _claude_tool() as (llm, requests):
        answer = await _ask(llm, "anthropic", _Open)

    assert answer == _Open(answer="x")
    [request] = requests
    assert "output_config" not in request  # the tool path, not the native grammar
    declared = request["tools"][0]["input_schema"]
    assert isinstance(declared, dict) and declared["required"] == ["answer"]


# --------------------------------------------------------------------- a union of objects
class _Ready(BaseModel):
    status: Literal["ready"] = "ready"
    summary: str = ""


class _Pending(BaseModel):
    status: Literal["pending"] = "pending"
    reason: str = ""


class _Colour(StrEnum):
    RED = "red"
    BLUE = "blue"


class _Shade(StrEnum):
    DARK = "dark"
    LIGHT = "light"


class _Tagged(OutputSchema):
    """A tagged union of two objects."""

    resolution: Annotated[_Ready | _Pending, Field(discriminator="status")]


class _Untagged(OutputSchema):
    """A plain union of two objects."""

    outcome: _Ready | _Pending


class _Nested(OutputSchema):
    """The union one level down, in a list."""

    steps: list[_Tagged] = Field(default_factory=list)


class _OneObject(OutputSchema):
    """An optional object and a union of scalars: no union of objects."""

    detail: _Ready | None = None
    tone: _Colour | _Shade | None = None
    count: int | str = 0


@pytest.mark.parametrize(
    ("provider", "schema", "carried"),
    [
        ("gemini", _Tagged, False),
        ("gemini", _Untagged, False),
        ("gemini", _Nested, False),
        ("gemini", _OneObject, True),
        ("gemini", _Answer, True),
        ("openai", _Tagged, True),
        ("anthropic", _Tagged, True),
        ("ollama", _Tagged, True),
    ],
)
def test_gemini_s_function_calling_carries_no_union_of_objects(
    provider: str, schema: type[OutputSchema], carried: bool
) -> None:
    assert native_door_carries(provider, schema) is carried


async def test_a_union_of_objects_is_asked_of_gemini_as_prompted_json() -> None:
    llm = MagicMock()
    llm.model_name = "m"
    llm.ainvoke = AsyncMock(
        return_value=AIMessage(content='{"resolution": {"status": "pending", "reason": "later"}}')
    )

    answer = await _ask(llm, "gemini", _Tagged)

    assert answer == _Tagged(resolution=_Pending(reason="later"))
    llm.with_structured_output.assert_not_called()  # no function is declared
    llm.bind_tools.assert_not_called()
    [call] = llm.ainvoke.await_args_list
    prompt = " ".join(str(message.content) for message in call.args[0])
    assert "resolution" in prompt  # the schema is written in the prompt


async def test_the_same_union_keeps_its_native_door_elsewhere() -> None:
    asked: list[tuple[object, dict[str, object]]] = []
    llm = _llm_answering(_Tagged(resolution=_Ready()), asked)

    answer = await _ask(llm, "openai", _Tagged)

    assert answer == _Tagged(resolution=_Ready())
    [(sent, kwargs)] = asked
    assert sent is _Tagged and kwargs.get("method") == "json_schema"

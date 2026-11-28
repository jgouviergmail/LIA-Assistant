"""A request form refused by the provider is sent ONCE in the form that compiles no grammar.

Measured 2026-11-24: Claude's native JSON refused a schema of fourteen optional properties
(« Schema is too complex for compilation ») on every call, thirteen passing; the door raised the
refusal and the feature it served stopped. The provider's documentation states explicit limits and
internal ones no static count predicts. So a refusal of the request's SHAPE (400, 422) is answered
by the same request in the provider's tolerant form — its native door with no grammar where it has
one (Claude's tool, OpenAI's non-strict function), else the prompt-engineered JSON — kept only if
it validates, counted, and remembered so the next call does not pay the refused round trip again.
The outcome classifies the refusal, never its words.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import httpx
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import Field, JsonValue, SecretStr

from src.infrastructure.llm import structured_output
from src.infrastructure.llm.client_retries import STREAM_BEGAN_NOTE
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.providers.anthropic_hooks import install_claude_hooks
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputCallError,
    StructuredOutputError,
    StructuredOutputRefusedError,
)
from src.infrastructure.llm.structured_output_forms import (
    reset_tolerated_forms,
    through_tolerant_form,
)
from src.infrastructure.observability.metrics_errors import llm_structured_output_outcomes_total

pytestmark = pytest.mark.unit

_REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


class _Verdict(OutputSchema):
    answer: str = Field(default="", description="The answer.")


@pytest.fixture(autouse=True)
def _fresh_forms() -> None:
    reset_tolerated_forms()


def _provider_error(status: int) -> anthropic.APIStatusError:
    response = httpx.Response(status, request=_REQUEST, json={})
    cls = anthropic.BadRequestError if status == 400 else anthropic.APIStatusError
    return cls("simulated", response=response, body=None)


def _refused(status: int = 400, *, constrained: bool = True) -> StructuredOutputRefusedError:
    error = _provider_error(status)
    refused = StructuredOutputRefusedError(
        status_code=status,
        provider="anthropic",
        schema_name="_Verdict",
        original_error=error,
        constrained=constrained,
    )
    refused.__cause__ = error
    return refused


def _outcome(outcome: str, provider: str = "anthropic") -> float:
    return float(
        llm_structured_output_outcomes_total.labels(
            provider=provider, schema="_Verdict", outcome=outcome
        )._value.get()
    )


class _Doors:
    """The two doors a form is sent through, each answering what it was told to."""

    def __init__(
        self,
        *,
        constrained: list[BaseException | _Verdict] | None = None,
        unconstrained: list[BaseException | _Verdict] | None = None,
        json_mode: list[BaseException | _Verdict] | None = None,
    ) -> None:
        self.answers = {
            "constrained": list(constrained or []),
            "unconstrained": list(unconstrained or []),
            "json": list(json_mode or []),
        }
        self.sent: list[str] = []

    async def _answer(self, form: str) -> _Verdict:
        self.sent.append(form)
        answer = self.answers[form].pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def native(self, allow_constrained: bool) -> Awaitable[_Verdict]:
        return self._answer("constrained" if allow_constrained else "unconstrained")

    def json(self) -> Awaitable[_Verdict]:
        return self._answer("json")


async def _send(doors: _Doors, provider: str = "anthropic", model: str = "m") -> _Verdict:
    return await through_tolerant_form(
        native=doors.native,
        json_mode=doors.json,
        llm=object(),
        provider=provider,
        model=model,
        schema_name="_Verdict",
    )


async def test_a_refused_grammar_is_answered_by_the_provider_s_own_door_without_one() -> None:
    rescued = _outcome("form_rescued")
    doors = _Doors(constrained=[_refused()], unconstrained=[_Verdict(answer="yes")])

    assert await _send(doors) == _Verdict(answer="yes")

    assert doors.sent == ["constrained", "unconstrained"]
    assert _outcome("form_rescued") == rescued + 1


async def test_the_next_call_goes_straight_to_the_form_that_was_accepted() -> None:
    doors = _Doors(
        constrained=[_refused()],
        unconstrained=[_Verdict(answer="a"), _Verdict(answer="b")],
    )
    await _send(doors)
    await _send(doors)
    assert doors.sent == ["constrained", "unconstrained", "unconstrained"]
    # Another schema, another model: each is learned on its own.
    other = _Doors(constrained=[_Verdict(answer="c")])
    assert await _send(other, model="other") == _Verdict(answer="c")
    assert other.sent == ["constrained"]


async def test_a_refused_form_that_compiled_no_grammar_tries_the_prompted_json() -> None:
    doors = _Doors(constrained=[_refused(constrained=False)], json_mode=[_Verdict(answer="j")])
    assert await _send(doors) == _Verdict(answer="j")
    assert doors.sent == ["constrained", "json"]


async def test_a_provider_with_no_unconstrained_native_door_tries_the_prompted_json() -> None:
    doors = _Doors(constrained=[_refused()], json_mode=[_Verdict(answer="g")])
    assert await _send(doors, provider="gemini") == _Verdict(answer="g")
    assert doors.sent == ["constrained", "json"]


@pytest.mark.parametrize("status", [401, 403, 404, 413])
async def test_a_refusal_no_other_shape_can_heal_is_said_as_itself(status: int) -> None:
    refused = _refused(status)
    doors = _Doors(constrained=[refused])
    with pytest.raises(StructuredOutputRefusedError) as caught:
        await _send(doors)
    assert caught.value is refused and doors.sent == ["constrained"]


async def test_when_the_tolerant_form_fails_too_the_first_refusal_is_said() -> None:
    refused_before = _outcome("form_refused")
    refused = _refused()
    second = StructuredOutputError("no answer", provider="anthropic", schema_name="_Verdict")
    doors = _Doors(constrained=[refused, _Verdict(answer="later")], unconstrained=[second])

    with pytest.raises(StructuredOutputRefusedError) as caught:
        await _send(doors)

    assert caught.value is refused
    assert _outcome("form_refused") == refused_before + 1
    # Nothing was learned: the next call tries the native form again.
    assert await _send(doors) == _Verdict(answer="later")
    assert doors.sent == ["constrained", "unconstrained", "constrained"]


async def test_a_refusal_after_the_first_byte_is_never_sent_again() -> None:
    refused = _refused()
    refused.__cause__.add_note(STREAM_BEGAN_NOTE)  # type: ignore[union-attr]
    doors = _Doors(constrained=[refused])
    with pytest.raises(StructuredOutputRefusedError):
        await _send(doors)
    assert doors.sent == ["constrained"]


async def test_a_failed_call_is_not_a_refused_shape() -> None:
    failed = StructuredOutputCallError("503", provider="anthropic", schema_name="_Verdict")
    doors = _Doors(constrained=[failed])
    with pytest.raises(StructuredOutputCallError):
        await _send(doors)
    assert doors.sent == ["constrained"]


# --------------------------------------------------------------------------- the door, wired
def _tool_answer(model: str, payload: dict[str, JsonValue]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "msg_tool",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [
                {"type": "tool_use", "id": "toolu_1", "name": "_Verdict", "input": payload}
            ],
            "stop_reason": "tool_use",
            "stop_sequence": None,
            "usage": {"input_tokens": 30, "output_tokens": 6},
        },
    )


@asynccontextmanager
async def _claude_refusing_its_grammar(
    model: str = "claude-haiku-5-5", *, thinking: bool = False
) -> AsyncIterator[tuple[ChatAnthropic, list[dict[str, JsonValue]]]]:
    """A Claude whose native JSON request is refused as too complex; its tool request answers."""
    requests: list[dict[str, JsonValue]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        if "format" in (payload.get("output_config") or {}):
            return httpx.Response(
                400,
                json={
                    "type": "error",
                    "error": {
                        "type": "invalid_request_error",
                        "message": "Schema is too complex for compilation.",
                    },
                },
            )
        return _tool_answer(model, {"answer": "kept"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        async with anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0) as sdk:
            llm = ChatAnthropic(
                model=model,
                anthropic_api_key=SecretStr("test"),
                max_tokens=1000,
                max_retries=0,
                thinking={"type": "adaptive"} if thinking else None,
            )
            llm.__dict__["_async_client"] = sdk
            install_claude_hooks(llm)
            yield llm, requests


async def test_the_door_rescues_a_strict_schema_openai_refuses_through_its_plain_function() -> None:
    """The strict json_schema refused, the same request as a non-strict function answers."""
    import openai

    asked: list[dict[str, object]] = []

    def with_structured_output(schema: type[_Verdict], **kwargs: object) -> MagicMock:
        asked.append(kwargs)
        runnable = MagicMock()
        if kwargs.get("strict"):
            response = httpx.Response(
                400, request=httpx.Request("POST", "https://api.openai.com/v1/responses")
            )
            runnable.ainvoke = AsyncMock(
                side_effect=openai.BadRequestError("schema refused", response=response, body=None)
            )
        else:
            runnable.ainvoke = AsyncMock(
                return_value={
                    "parsed": _Verdict(answer="plain"),
                    "raw": AIMessage(content=""),
                    "parsing_error": None,
                }
            )
        return runnable

    llm = MagicMock()
    llm.model_name = "gpt-6"
    llm.with_structured_output.side_effect = with_structured_output
    with patch.object(structured_output, "enforce_usage_limit", AsyncMock()):
        answer = await get_structured_output(
            llm, [HumanMessage(content="hi")], _Verdict, provider="openai"
        )

    assert answer == _Verdict(answer="plain")
    assert [(a.get("method"), a.get("strict")) for a in asked] == [
        ("json_schema", True),
        ("function_calling", None),
    ]


@pytest.mark.parametrize("thinking", [False, True], ids=["forced_tool", "thinking_auto_tool"])
async def test_the_door_rescues_a_grammar_claude_refuses_through_its_tool(thinking: bool) -> None:
    async def ask(llm: ChatAnthropic) -> _Verdict:
        with patch.object(structured_output, "enforce_usage_limit", AsyncMock()):
            return await get_structured_output(
                llm, [HumanMessage(content="hi")], _Verdict, provider="anthropic"
            )

    async with _claude_refusing_its_grammar(thinking=thinking) as (llm, requests):
        assert await ask(llm) == _Verdict(answer="kept")
        assert ["format" in (r.get("output_config") or {}) for r in requests] == [True, False]
        assert requests[1].get("tools")
        # A thinking Claude keeps its thinking: the tool is offered, never forced.
        choice = (requests[1].get("tool_choice") or {}).get("type")  # type: ignore[union-attr]
        assert choice == ("auto" if thinking else "tool")
        # Remembered: the second call sends the tool request alone.
        assert await ask(llm) == _Verdict(answer="kept")
        assert len(requests) == 3 and "format" not in (requests[2].get("output_config") or {})


def test_a_settled_pair_exports_its_form_series() -> None:
    """``StructuredOutputFormRefused`` reads ``increase()``: a series born with its first
    rescue or refusal would hide it. No list names every provider and schema in use,
    so the first response a pair settles exports its form series at zero (ADR-119)."""
    from uuid import uuid4

    from prometheus_client import REGISTRY

    from src.infrastructure.llm.structured_output_results import count_outcome

    provider = f"proof-{uuid4().hex}"
    labels = {"provider": provider, "schema": "ProofSchema"}
    count_outcome(provider, "ProofSchema", "exact")

    sample = REGISTRY.get_sample_value
    assert sample("llm_structured_output_outcomes_total", {**labels, "outcome": "exact"}) == 1.0
    for outcome in ("form_rescued", "form_refused"):
        assert sample("llm_structured_output_outcomes_total", {**labels, "outcome": outcome}) == 0.0

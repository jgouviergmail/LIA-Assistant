"""Claude extraction requires a result, even when there is nothing to extract.

The real SDK runs against an HTTP transport: an optional tool may end with no
content, whereas a JSON output schema requires an explicit extraction result.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import anthropic
import httpx
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import JsonValue, SecretStr
from structlog.testing import capture_logs

from src.domains.agents.services.open_loop_extractor import OpenLoopExtraction
from src.infrastructure.llm import structured_output
from src.infrastructure.llm.providers.anthropic_hooks import install_claude_hooks
from src.infrastructure.llm.structured_output import (
    _get_native_structured_output,
    get_structured_output_with_retry,
)
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputError,
    StructuredOutputRefusedError,
    StructuredOutputTruncatedError,
)
from src.infrastructure.llm.token_capture import TokenCaptureHandler

pytestmark = pytest.mark.unit


@asynccontextmanager
async def _claude(
    text: str,
    *,
    stop_reason: str = "end_turn",
    model: str = "claude-haiku-5-5",
    first: tuple[str, str] | None = None,
) -> AsyncIterator[tuple[ChatAnthropic, list[dict[str, JsonValue]]]]:
    """Keep SDK serialization, parsing and resource ownership real.

    ``first`` is the text and stop reason of the first answer, when it differs
    from every later one.
    """
    requests: list[dict[str, JsonValue]] = []
    every_other = (text, stop_reason)

    def answer(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        text, stop_reason = first if first is not None and len(requests) == 1 else every_other
        # Reproduce the production miss on the optional-tool request. Only a
        # request carrying the schema gets the JSON answer in this fixture.
        constrained = "format" in payload.get("output_config", {})
        content = [{"type": "text", "text": text}] if constrained and text else []
        return httpx.Response(
            200,
            json={
                "id": "msg_extraction",
                "type": "message",
                "role": "assistant",
                "model": model,
                "content": content,
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "usage": {"input_tokens": 30, "output_tokens": 6 if content else 0},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        async with anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0) as sdk:
            llm = ChatAnthropic(
                model=model,
                anthropic_api_key=SecretStr("test"),
                max_tokens=10000,
                thinking={"type": "adaptive", "display": "omitted"},
                output_config={"effort": "medium"},
                max_retries=0,
            )
            llm.__dict__["_async_client"] = sdk
            install_claude_hooks(llm)
            yield llm, requests


@pytest.mark.parametrize(
    "model",
    [
        "claude-haiku-5-5",
        "claude-sonnet-5-5",
        "claude-fable-5-2",
        "claude-opus-5-6",
        "claude-sonnet-5-6",
    ],
)
@pytest.mark.parametrize(
    "payload",
    [
        {"items": []},
        {
            "items": [
                {
                    "action": "open",
                    "subject": "Send the agreed estimate",
                    "direction": "user_owes",
                    "counterparty": None,
                    "due_hint_iso": None,
                    "loop_id": None,
                }
            ]
        },
    ],
)
async def test_extraction_requires_json_and_preserves_the_configured_thinking(
    model: str, payload: dict[str, JsonValue]
) -> None:
    """An optional tool would lose the empty answer; forced use would skip thinking."""
    async with _claude(json.dumps(payload), model=model) as (llm, requests):
        tokens = TokenCaptureHandler(model)
        result = await _get_native_structured_output(
            llm,
            [SystemMessage(content="Report through the structured tool."), HumanMessage("Extract")],
            OpenLoopExtraction,
            "anthropic",
            config={"callbacks": [tokens]},
        )
    assert result == OpenLoopExtraction.model_validate(payload)
    assert len(requests) == 1
    assert tokens.tokens_in == 30 and tokens.tokens_out == 6
    request = requests[0]
    assert "tools" not in request and "tool_choice" not in request
    assert request["thinking"] == {"type": "adaptive", "display": "omitted"}
    output = request["output_config"]
    assert isinstance(output, dict)
    assert output["effort"] == "medium"
    output_format = output["format"]
    assert isinstance(output_format, dict)
    assert output_format["type"] == "json_schema"
    schema = output_format["schema"]
    assert isinstance(schema, dict)
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize(
    ("text", "stop_reason", "error_type"),
    [
        ("", "end_turn", StructuredOutputError),
        ('{"items":[', "max_tokens", StructuredOutputTruncatedError),
        ('{"items":[', "model_context_window_exceeded", StructuredOutputTruncatedError),
        ("Request refused", "refusal", StructuredOutputError),
        ('{"items":[]}', "refusal", StructuredOutputError),
        ('{"items":[{"action":"invent"}]}', "end_turn", StructuredOutputError),
    ],
)
async def test_missing_refused_or_cut_output_never_becomes_an_empty_extraction(
    text: str, stop_reason: str, error_type: type[StructuredOutputError]
) -> None:
    """A missing result is a failure, never evidence that no commitments exist."""
    async with _claude(text, stop_reason=stop_reason) as (llm, requests):
        with pytest.raises(error_type):
            await _get_native_structured_output(
                llm,
                [HumanMessage("Extract")],
                OpenLoopExtraction,
                "anthropic",
            )
    assert len(requests) == 1


@pytest.mark.parametrize("text", ["", '{"items":[', '{"items":[]}'])
async def test_output_the_provider_could_not_match_is_discarded_never_repaired(text: str) -> None:
    """The models after Claude 5.5 may stop on ``schema_enforcement_failed`` (HTTP 200).

    The vendor says to discard what came back, whatever it looks like: closing the
    cut one's brackets would file « no commitment » for an answer never written.
    """
    async with _claude(text, stop_reason="schema_enforcement_failed", model="claude-opus-5-6") as (
        llm,
        requests,
    ):
        with capture_logs() as logs, pytest.raises(StructuredOutputError) as failure:
            await _get_native_structured_output(
                llm,
                [HumanMessage("Extract")],
                OpenLoopExtraction,
                "anthropic",
            )
    # Neither class the retry wrapper gives up on: the same request may match next time.
    assert not isinstance(
        failure.value, StructuredOutputTruncatedError | StructuredOutputRefusedError
    )
    assert len(requests) == 1
    rejected = [log for log in logs if log["event"] == "structured_output_tool_call_rejected"]
    assert [log["reason"] for log in rejected] == ["provider could not match the schema"]


async def test_the_retry_wrapper_asks_again_for_output_the_provider_could_not_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """« Retry a limited number of times » (migration guide, 2026-12-21): the wrapper's bound."""
    monkeypatch.setattr(structured_output, "enforce_usage_limit", AsyncMock())
    async with _claude(
        '{"items":[]}',
        first=('{"items":[', "schema_enforcement_failed"),
        model="claude-sonnet-5-6",
    ) as (llm, requests):
        result = await get_structured_output_with_retry(
            llm=llm,
            messages=[HumanMessage("Extract")],
            schema=OpenLoopExtraction,
            provider="anthropic",
        )
    assert result.items == []
    assert len(requests) == 2


@pytest.mark.parametrize("stop_reason", ["max_tokens", "model_context_window_exceeded"])
async def test_complete_json_at_the_token_boundary_is_kept(stop_reason: str) -> None:
    async with _claude('{"items":[]}', stop_reason=stop_reason) as (llm, requests):
        result = await _get_native_structured_output(
            llm,
            [HumanMessage("Extract")],
            OpenLoopExtraction,
            "anthropic",
        )
    assert result.items == []
    assert len(requests) == 1

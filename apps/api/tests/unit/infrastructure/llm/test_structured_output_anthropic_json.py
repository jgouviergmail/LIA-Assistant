"""Claude extraction requires a result, even when there is nothing to extract.

The real SDK runs against an HTTP transport: an optional tool may end with no
content, whereas a JSON output schema requires an explicit extraction result.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anthropic
import httpx
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import JsonValue, SecretStr

from src.domains.agents.services.open_loop_extractor import OpenLoopExtraction
from src.infrastructure.llm.providers.anthropic_hooks import install_claude_hooks
from src.infrastructure.llm.structured_output import _get_native_structured_output
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputError,
    StructuredOutputTruncatedError,
)
from src.infrastructure.llm.token_capture import TokenCaptureHandler

pytestmark = pytest.mark.unit


def _stream(text: str, model: str, stop_reason: str) -> httpx.Response:
    """A provider stream with a thinking block and the final JSON text."""
    events: list[dict[str, JsonValue]] = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_extraction",
                "type": "message",
                "role": "assistant",
                "model": model,
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 30, "output_tokens": 0},
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "thinking", "thinking": "", "signature": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "thinking_delta", "thinking": "Checking commitments."},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "signature_delta", "signature": "test_signature"},
        },
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 1},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"input_tokens": 30, "output_tokens": 6},
        },
        {"type": "message_stop"},
    ]
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content="".join(
            f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events
        ),
    )


@asynccontextmanager
async def _claude(
    text: str,
    *,
    stop_reason: str = "end_turn",
    model: str = "claude-haiku-5-5",
) -> AsyncIterator[tuple[ChatAnthropic, list[dict[str, JsonValue]]]]:
    """Keep SDK serialization, parsing and resource ownership real."""
    requests: list[dict[str, JsonValue]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        # Reproduce the production miss on the optional-tool request. Only a
        # request carrying the schema gets the JSON answer in this fixture.
        constrained = "format" in payload.get("output_config", {})
        content = [{"type": "text", "text": text}] if constrained and text else []
        if payload.get("stream"):
            return _stream(text if constrained else "", model, stop_reason)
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


@pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-fable-5-2"])
@pytest.mark.parametrize("streaming", [False, True])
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
    model: str, payload: dict[str, JsonValue], streaming: bool
) -> None:
    """An optional tool would lose the empty answer; forced use would skip thinking."""
    async with _claude(json.dumps(payload), model=model) as (llm, requests):
        reasoning: list[str] = []
        tokens = TokenCaptureHandler(model)
        result = await _get_native_structured_output(
            llm,
            [SystemMessage(content="Report through the structured tool."), HumanMessage("Extract")],
            OpenLoopExtraction,
            "anthropic",
            reasoning_emit=reasoning.append if streaming else None,
            config={"callbacks": [tokens]},
        )
    assert result == OpenLoopExtraction.model_validate(payload)
    assert len(requests) == 1
    assert tokens.tokens_in == 30 and tokens.tokens_out == 6
    assert "".join(reasoning) == ("Checking commitments." if streaming else "")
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
        ("Request refused", "refusal", StructuredOutputError),
        ('{"items":[]}', "refusal", StructuredOutputError),
        ('{"items":[{"action":"invent"}]}', "end_turn", StructuredOutputError),
    ],
)
@pytest.mark.parametrize("streaming", [False, True])
async def test_missing_refused_or_cut_output_never_becomes_an_empty_extraction(
    text: str, stop_reason: str, error_type: type[StructuredOutputError], streaming: bool
) -> None:
    """A missing result is a failure, never evidence that no commitments exist."""
    async with _claude(text, stop_reason=stop_reason) as (llm, requests):
        reasoning: list[str] = []
        with pytest.raises(error_type):
            await _get_native_structured_output(
                llm,
                [HumanMessage("Extract")],
                OpenLoopExtraction,
                "anthropic",
                reasoning_emit=reasoning.append if streaming else None,
            )
    assert len(requests) == 1


@pytest.mark.parametrize("streaming", [False, True])
async def test_complete_json_at_the_token_boundary_is_kept(streaming: bool) -> None:
    async with _claude('{"items":[]}', stop_reason="max_tokens") as (llm, requests):
        reasoning: list[str] = []
        result = await _get_native_structured_output(
            llm,
            [HumanMessage("Extract")],
            OpenLoopExtraction,
            "anthropic",
            reasoning_emit=reasoning.append if streaming else None,
        )
    assert result.items == []
    assert len(requests) == 1

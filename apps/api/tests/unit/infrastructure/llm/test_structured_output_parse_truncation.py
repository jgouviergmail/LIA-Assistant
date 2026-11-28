"""An answer the provider cut is said cut, even when the SDK's own parse fails first (ADR-275).

Measured 2026-11-25 (LS-2 proof): a strict OpenAI answer cut at the output budget reached the
door as « Pydantic validation failed ». langchain-openai lets the OpenAI SDK parse a Pydantic
``text_format`` itself (the Responses API, outside streaming), so the cut JSON fails that parse
before any message exists — and the retry wrapper resent the unchanged request up to three
times, each paid in full. The provider's verdict is in the HTTP body the adapter attaches to the
exception; the Chat Completions parse says it with its own type. Both are read structurally.

These tests drive the REAL adapters over a controlled transport: the shape of the failure is the
installed libraries', not a fake's.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import Field, SecretStr

from src.infrastructure.llm import structured_output
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import (
    get_structured_output,
    get_structured_output_with_retry,
)
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputError,
    StructuredOutputTruncatedError,
)

pytestmark = pytest.mark.unit

#: A JSON answer cut mid-string, as a provider stopped at its budget leaves it.
_CUT = '{"title": "Quarterly", "items": ["fir'


class _Report(OutputSchema):
    title: str = Field(description="A title.")
    items: list[str] = Field(default_factory=list, description="The items.")


def _responses_body(status: str, reason: str | None, text: str) -> dict[str, Any]:
    """A Responses API answer: one message whose text is ``text``."""
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 1,
        "model": "gpt-6",
        "status": status,
        "incomplete_details": {"reason": reason} if reason else None,
        "output": [
            {
                "type": "message",
                "id": "msg_1",
                "status": status,
                "role": "assistant",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 12,
            "output_tokens": 8,
            "total_tokens": 20,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }


def _chat_body(finish_reason: str, text: str) -> dict[str, Any]:
    """A Chat Completions answer whose content is ``text``."""
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1,
        "model": "gpt-6",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": text, "refusal": None},
            }
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
    }


@asynccontextmanager
async def _openai(
    body: dict[str, Any], *, responses: bool
) -> AsyncIterator[tuple[ChatOpenAI, list[dict[str, Any]]]]:
    """A real ChatOpenAI whose provider answers ``body`` to every request it is sent."""
    requests: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        llm = ChatOpenAI(
            model="gpt-6",
            api_key=SecretStr("test"),
            use_responses_api=responses,
            max_retries=0,
            http_async_client=http,
        )
        with patch.object(structured_output, "enforce_usage_limit", AsyncMock()):
            yield llm, requests


async def _ask(llm: ChatOpenAI) -> _Report:
    return await get_structured_output(
        llm, [HumanMessage(content="Write the report.")], _Report, provider="openai"
    )


async def test_a_strict_answer_cut_at_the_budget_is_a_truncation_on_the_responses_api() -> None:
    body = _responses_body("incomplete", "max_output_tokens", _CUT)
    async with _openai(body, responses=True) as (llm, requests):
        with pytest.raises(StructuredOutputTruncatedError):
            await _ask(llm)
    assert len(requests) == 1
    assert requests[0]["text"]["format"]["strict"] is True  # the strict path, parsed by the SDK


async def test_a_chat_completions_answer_cut_at_the_budget_is_a_truncation_too() -> None:
    async with _openai(_chat_body("length", _CUT), responses=False) as (llm, requests):
        with pytest.raises(StructuredOutputTruncatedError):
            await _ask(llm)
    assert len(requests) == 1
    assert requests[0]["response_format"]["json_schema"]["strict"] is True


async def test_the_retry_wrapper_never_resends_a_cut_strict_answer() -> None:
    body = _responses_body("incomplete", "max_output_tokens", _CUT)
    async with _openai(body, responses=True) as (llm, requests):
        with pytest.raises(StructuredOutputTruncatedError):
            await get_structured_output_with_retry(
                llm, [HumanMessage(content="Write the report.")], _Report, provider="openai"
            )
    assert len(requests) == 1


@pytest.mark.parametrize(
    "body",
    [
        # Complete, but not the schema: the model's defect, retried as before.
        _responses_body("completed", None, '{"items": "not a list"}'),
        # Stopped for another reason than the budget: no truncation is invented.
        _responses_body("incomplete", "content_filter", _CUT),
    ],
    ids=["complete_but_invalid", "content_filter"],
)
async def test_any_other_failed_parse_stays_a_validation_failure(body: dict[str, Any]) -> None:
    async with _openai(body, responses=True) as (llm, _requests):
        with pytest.raises(StructuredOutputError) as raised:
            await _ask(llm)
    assert not isinstance(raised.value, StructuredOutputTruncatedError)

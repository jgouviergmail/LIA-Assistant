"""A stream may stay silent as long as its slot lets a call last (ADR-221).

LangChain's chat classes that watch an async stream cut it when no chunk came for
``stream_chunk_timeout`` seconds — 120 by default, before the stream opens too from
langchain-openai 1.8 and langchain-anthropic 1.9. LIA never set it: a slot whose
administrator granted 300 seconds lost a silent stream at 120, by a constant no screen
shows. The bound is the timeout the client applies, for every family whose class watches.

The models are the ones ``ProviderAdapter`` builds; the last tests drive a real client
over a transport with no network, on a stream that goes silent.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, get_args
from unittest.mock import patch

import httpx
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage

from src.infrastructure.llm.providers import adapter as adapter_module
from src.infrastructure.llm.providers.adapter import ProviderAdapter, ProviderType

pytestmark = pytest.mark.unit

#: One model per family; the OpenAI wire is built for each provider that rides it.
FAMILIES: dict[str, str] = {
    "openai": "gpt-4.1-mini",
    "deepseek": "deepseek-chat",
    "perplexity": "sonar",
    "qwen": "qwen-plus",
    "anthropic": "claude-haiku-4-5",
    "gemini": "gemini-2.5-flash",
    "ollama": "qwen3:4b",
}
#: The families whose class watched a stream before the uplift: the floor of this test.
OPENAI_WIRE = {"openai", "deepseek", "perplexity", "qwen"}
SLOT_SECONDS = 300.0


def _build(provider: str, *, timeout_seconds: float | None = SLOT_SECONDS, **slot: Any) -> Any:
    with (
        patch.object(
            adapter_module,
            "_require_api_key",
            lambda name: "http://ollama.test" if name == "ollama" else "sk-test",
        ),
        patch.object(adapter_module, "_get_base_url", lambda _name: "http://provider.test/v1"),
    ):
        return ProviderAdapter.create_llm(
            provider=provider,  # type: ignore[arg-type]
            model=FAMILIES[provider],
            temperature=0.0,
            max_tokens=64,
            streaming=True,
            llm_type="response",
            timeout_seconds=timeout_seconds,
            **slot,
        )


def _watches(llm: BaseChatModel) -> bool:
    return "stream_chunk_timeout" in type(llm).model_fields


def _own_default(llm: BaseChatModel) -> float | None:
    field = type(llm).model_fields["stream_chunk_timeout"]
    return field.get_default(call_default_factory=True)  # type: ignore[no-any-return]


def test_every_provider_is_a_family_of_this_test() -> None:
    assert set(get_args(ProviderType)) == set(FAMILIES)


def test_the_openai_wire_watches_its_streams() -> None:
    """Without it the test below would hold nothing."""
    assert {name for name in FAMILIES if _watches(_build(name))} >= OPENAI_WIRE


@pytest.mark.parametrize("provider", sorted(FAMILIES))
def test_a_watched_stream_is_bound_by_the_time_of_its_slot(provider: str) -> None:
    llm = _build(provider)
    if _watches(llm):
        assert llm.stream_chunk_timeout == SLOT_SECONDS


@pytest.mark.parametrize("provider", sorted(OPENAI_WIRE - {"openai"}))
def test_the_timeout_an_administrator_wrote_for_the_client_bounds_its_silence(
    provider: str,
) -> None:
    """``provider_config`` may give the client another timeout: the silence follows it."""
    llm = _build(provider, provider_config=json.dumps({"timeout": 45}))
    assert llm.stream_chunk_timeout == 45.0


@pytest.mark.parametrize("provider", sorted(OPENAI_WIRE))
def test_a_silence_an_administrator_wrote_for_the_slot_stands(provider: str) -> None:
    """Whatever builds the client: OpenAI's own builder takes a fixed list of settings,
    and dropped this one until 2026-12-23."""
    llm = _build(provider, provider_config=json.dumps({"stream_chunk_timeout": 15}))

    assert llm.stream_chunk_timeout == 15.0


@pytest.mark.parametrize("provider", sorted(OPENAI_WIRE))
def test_a_slot_without_a_time_keeps_the_class_s_own_bound(provider: str) -> None:
    llm = _build(provider, timeout_seconds=None)
    assert llm.stream_chunk_timeout == _own_default(llm)


class _SilentAfterItsFirstWords(httpx.AsyncByteStream):
    """A chat-completions stream that says a word, then nothing for ``silence`` seconds."""

    def __init__(self, silence: float) -> None:
        self._silence = silence

    @staticmethod
    def _chunk(delta: dict[str, Any], finish: str | None = None) -> bytes:
        event = {
            "id": "chatcmpl-silent",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": FAMILIES["deepseek"],
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        return f"data: {json.dumps(event)}\n\n".encode()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._chunk({"role": "assistant", "content": "One"})
        await asyncio.sleep(self._silence)
        yield self._chunk({"content": " two"}, finish="stop")
        yield b"data: [DONE]\n\n"


async def _read_a_stream_silent_for(silence: float, *, slot_seconds: float) -> str:
    llm = _build("deepseek", timeout_seconds=slot_seconds)

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_SilentAfterItsFirstWords(silence),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        llm.root_async_client._client = http
        return "".join([str(chunk.content) async for chunk in llm.astream([HumanMessage("x")])])


async def test_a_stream_silent_longer_than_its_slot_is_cut() -> None:
    with pytest.raises(TimeoutError):
        await _read_a_stream_silent_for(0.6, slot_seconds=0.1)


async def test_a_stream_silent_for_less_than_its_slot_is_read_whole() -> None:
    assert await _read_a_stream_silent_for(0.2, slot_seconds=5.0) == "One two"

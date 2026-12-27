"""One structured answer, in the bytes each provider sends for it, read by the client LIA builds.

A hand-built ``AIMessage`` skips the part that matters when an answer stops early: what the
SDK and its LangChain adapter make of the bytes. LangChain closes an unfinished JSON when it
aggregates a stream and when it parses a text (``parse_partial_json``), so an answer cut in
the middle of a word reached LIA as a whole, shorter one (ADR-275 amendment 2026-12-22).

So the replies here are bytes, in the shape of each vendor's reference, handed by a transport
with no network to the client :class:`ProviderAdapter` builds. The request decides the shape:
a call when it declares a function, a text otherwise, events when it streams.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import cache
from types import MappingProxyType
from typing import Any, Final, Literal, cast
from unittest.mock import patch

import httpx
from langchain_core.language_models import BaseChatModel

from src.infrastructure.llm.providers import adapter as adapter_module
from src.infrastructure.llm.providers.adapter import ProviderAdapter, ProviderType

#: How the provider says the answer ended: finished, cut at the output budget, or declined.
#: « silent » is no answer at all: the request was sent, and nothing came back in time.
#: « unknown » is an end said in a word of the provider's own that nobody has read yet.
#: « dropped » is a stream that closes cleanly before its provider said how it ended: what
#: was written arrives, and nothing after it.
End = Literal["finished", "cut", "declined", "silent", "unknown", "dropped"]

#: A stop word no SDK declares and no vendor documents: what a provider adds tomorrow.
UNKNOWN_STOP: Final = "tidal_pause"


@dataclass(frozen=True)
class Wire:
    """What a provider wrote before it stopped, and why it says it stopped.

    Attributes:
        written: The JSON of the structure, as far as it was written.
        end: The provider's own word on the end of it.
    """

    written: str
    end: End


@dataclass
class Exchange:
    """The model a test asks, and what reached its provider.

    Attributes:
        llm: The client LIA builds for the slot.
        requests: The body of every request sent, in order.
    """

    llm: BaseChatModel
    requests: list[dict[str, Any]] = field(default_factory=list)


def _halves(written: str) -> tuple[str, str]:
    """A stream never brings a structure in one piece."""
    middle = len(written) // 2
    return written[:middle], written[middle:]


def _events(events: list[dict[str, Any]], *, named: bool = False, done: bool = False) -> str:
    lines = [
        (f"event: {event['type']}\n" if named else "") + f"data: {json.dumps(event)}\n\n"
        for event in events
    ]
    return "".join(lines) + ("data: [DONE]\n\n" if done else "")


def _sse(content: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)


def _never_whole(wire: Wire) -> None:
    """An answer asked in one piece cannot « drop »: the body would not parse at all."""
    if wire.end == "dropped":
        raise httpx.RemoteProtocolError("peer closed connection without a complete body")


# --------------------------------------------------------------- the OpenAI wire (chat completions)
def _chat_completions(body: dict[str, Any], wire: Wire) -> httpx.Response:
    """DeepSeek, Perplexity and Qwen."""
    tool = body["tools"][0]["function"]["name"] if body.get("tools") else None
    stops = {
        "finished": "tool_calls" if tool else "stop",
        "declined": "content_filter",
        "unknown": UNKNOWN_STOP,
    }
    finish_reason = stops.get(wire.end, "length")
    usage = {"prompt_tokens": 9, "completion_tokens": 20, "total_tokens": 29}
    base = {"id": "chatcmpl-1", "created": 1, "model": body["model"]}

    def said(text: str, *, first: bool) -> dict[str, Any]:
        if tool is None:
            return {"content": text}
        call: dict[str, Any] = {"index": 0, "function": {"arguments": text}}
        if first:
            call = {"index": 0, "id": "c1", "type": "function", "function": {}}
            call["function"] = {"name": tool, "arguments": text}
        return {"tool_calls": [call]}

    if not body.get("stream"):
        _never_whole(wire)
        message = {"role": "assistant", "content": None, **said(wire.written, first=True)}
        choice = {"index": 0, "message": message, "finish_reason": finish_reason}
        answer = {**base, "object": "chat.completion", "choices": [choice], "usage": usage}
        return httpx.Response(200, json=answer)
    first, second = _halves(wire.written)
    deltas: list[tuple[dict[str, Any], str | None]] = [
        ({"role": "assistant", **said(first, first=True)}, None),
        (said(second, first=False), None),
        ({}, finish_reason),
    ]
    chunk = {**base, "object": "chat.completion.chunk"}
    events = [
        {**chunk, "choices": [{"index": 0, "delta": delta, "finish_reason": stop}]}
        for delta, stop in deltas
    ]
    if wire.end == "dropped":
        return _sse(_events(events[:2]))
    return _sse(_events([*events, {**chunk, "choices": [], "usage": usage}], done=True))


# --------------------------------------------------------------------------- the OpenAI Responses API
def _responses(body: dict[str, Any], wire: Wire) -> httpx.Response:
    tool = body["tools"][0]["name"] if body.get("tools") else None
    status = "completed" if wire.end == "finished" else "incomplete"
    reasons = {
        "cut": "max_output_tokens",
        "declined": "content_filter",
        "unknown": UNKNOWN_STOP,
    }
    reason = reasons.get(wire.end)
    item: dict[str, Any] = {"id": "item_1", "status": status}
    if tool is None:
        text = {"type": "output_text", "text": wire.written, "annotations": []}
        item |= {"type": "message", "role": "assistant", "content": [text]}
    else:
        item |= {"type": "function_call", "call_id": "c1", "name": tool, "arguments": wire.written}
    answer = {
        "id": "resp_1",
        "object": "response",
        "created_at": 1,
        "model": body["model"],
        "status": status,
        "error": None,
        "incomplete_details": {"reason": reason} if reason else None,
        "output": [item],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 9,
            "output_tokens": 20,
            "total_tokens": 29,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }
    if not body.get("stream"):
        _never_whole(wire)
        return httpx.Response(200, json=answer)
    opened = {**item, "status": "in_progress"}
    opened |= {"content": []} if tool is None else {"arguments": ""}
    delta = (
        "response.output_text.delta" if tool is None else "response.function_call_arguments.delta"
    )
    where = {"item_id": "item_1", "output_index": 0, "content_index": 0}
    pending = {**answer, "status": "in_progress", "incomplete_details": None, "output": []}
    events: list[dict[str, Any]] = [
        {"type": "response.created", "response": pending},
        {"type": "response.output_item.added", "output_index": 0, "item": opened},
        *({"type": delta, **where, "delta": half} for half in _halves(wire.written)),
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": f"response.{status}", "response": answer},
    ]
    if wire.end == "dropped":
        events = events[:-2]
    numbered = [{**event, "sequence_number": index} for index, event in enumerate(events)]
    return _sse(_events(numbered, named=True))


# ------------------------------------------------------------------------------------------ Anthropic
def _anthropic(body: dict[str, Any], wire: Wire) -> httpx.Response:
    tool = body["tools"][0]["name"] if body.get("tools") else None
    stops = {
        "finished": "tool_use" if tool else "end_turn",
        "declined": "refusal",
        "unknown": UNKNOWN_STOP,
    }
    delta: dict[str, Any] = {
        "stop_reason": stops.get(wire.end, "max_tokens"),
        "stop_sequence": None,
        "stop_details": None,
    }
    if wire.end == "declined":
        delta["stop_details"] = {"type": "refusal", "category": "cyber", "explanation": None}
    usage = {"input_tokens": 9, "output_tokens": 20}
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"]}
    if not body.get("stream"):
        _never_whole(wire)
        block: dict[str, Any] = {"type": "text", "text": wire.written}
        if tool is not None:
            # The API hands a cut call back as an object: what was written of it, closed.
            block = {"type": "tool_use", "id": "toolu_1", "name": tool, "input": {}}
            block["input"] = _closed(wire.written)
        return httpx.Response(200, json={**message, "content": [block], **delta, "usage": usage})
    opened: dict[str, Any] = {"type": "text", "text": ""}
    kind, key = "text_delta", "text"
    if tool is not None:
        opened = {"type": "tool_use", "id": "toolu_1", "name": tool, "input": {}}
        kind, key = "input_json_delta", "partial_json"
    start = {**message, "content": [], "stop_reason": None, "stop_sequence": None}
    events: list[dict[str, Any]] = [
        {"type": "message_start", "message": {**start, "usage": {**usage, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": opened},
        *(
            {"type": "content_block_delta", "index": 0, "delta": {"type": kind, key: half}}
            for half in _halves(wire.written)
        ),
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": delta, "usage": {"output_tokens": 20}},
        {"type": "message_stop"},
    ]
    if wire.end == "dropped":
        events = events[:-3]
    return _sse(_events(events, named=True))


def _closed(written: str) -> dict[str, Any]:
    """What was written of an object, its open strings and brackets closed."""
    from langchain_core.utils.json import parse_partial_json

    return cast(dict[str, Any], parse_partial_json(written))


# --------------------------------------------------------------------------------------------- Gemini
def _gemini(body: dict[str, Any], wire: Wire, *, stream: bool) -> httpx.Response:
    declared = body.get("tools")
    part: dict[str, Any] = {"text": wire.written}
    if declared:
        # A function call is an object on this wire: it comes whole, or it does not come.
        name = declared[0]["functionDeclarations"][0]["name"]
        part = {"functionCall": {"name": name, "args": _whole(wire.written)}}
    stops = {
        "finished": "STOP",
        "cut": "MAX_TOKENS",
        "declined": "SAFETY",
        "unknown": UNKNOWN_STOP.upper(),
    }
    came = not declared or _whole(wire.written) is not None
    candidate: dict[str, Any] = {
        "index": 0,
        "content": {"role": "model", "parts": [part] if came else []},
    }
    if wire.end != "dropped":
        candidate["finishReason"] = stops[wire.end]
    usage = {"promptTokenCount": 9, "candidatesTokenCount": 20, "totalTokenCount": 29}
    answer = {"candidates": [candidate], "usageMetadata": usage, "modelVersion": "m"}
    if stream:
        return _sse(_events([answer]))
    _never_whole(wire)
    return httpx.Response(200, json=answer)


def _whole(written: str) -> dict[str, Any] | None:
    try:
        return cast(dict[str, Any], json.loads(written))
    except ValueError:
        return None


# --------------------------------------------------------------------------------------------- Ollama
def _ollama(body: dict[str, Any], wire: Wire) -> httpx.Response:
    """Always a stream of lines; no refusal of its own to declare."""
    base = {"model": body["model"], "created_at": "2026-12-22T00:00:00Z"}
    lines: list[dict[str, Any]] = [
        {**base, "message": {"role": "assistant", "content": half}, "done": False}
        for half in _halves(wire.written)
    ]
    stops = {"finished": "stop", "unknown": UNKNOWN_STOP}
    ended = {"done": True, "done_reason": stops.get(wire.end, "length")}
    counted = {"prompt_eval_count": 9, "eval_count": 20}
    if wire.end != "dropped":
        lines.append({**base, "message": {"role": "assistant", "content": ""}, **ended, **counted})
    content = "".join(f"{json.dumps(line)}\n" for line in lines)
    return httpx.Response(200, headers={"content-type": "application/x-ndjson"}, content=content)


#: The wire of each provider LIA serves, and the verdicts it has a word for.
_WIRES: Final[Mapping[str, Callable[[dict[str, Any], Wire], httpx.Response]]] = MappingProxyType(
    {
        "openai": _responses,
        "anthropic": _anthropic,
        "deepseek": _chat_completions,
        "perplexity": _chat_completions,
        "qwen": _chat_completions,
        "ollama": _ollama,
    }
)


def declares_refusals(provider: str) -> bool:
    """Whether the provider has a word for an answer it declined (Ollama has none)."""
    return provider != "ollama"


@cache
def _client(
    provider: ProviderType, model: str, streaming: bool, slot: tuple[tuple[str, Any], ...]
) -> BaseChatModel:
    """The client LIA builds, built once: only its transport changes from a test to the next."""
    with (
        patch.object(
            adapter_module,
            "_require_api_key",
            lambda name: "http://ollama.test" if name == "ollama" else "sk-test",
        ),
        patch.object(adapter_module, "_get_base_url", lambda _name: "http://provider.test/v1"),
    ):
        return ProviderAdapter.create_llm(
            provider=provider,
            model=model,
            temperature=0.0,
            max_tokens=2000,
            streaming=streaming,
            llm_type="response",
            timeout_seconds=30.0,
            **dict(slot),
        )


@asynccontextmanager
async def provider_answering(
    provider: ProviderType, model: str, wire: Wire, *, streaming: bool = False, **slot: Any
) -> AsyncIterator[Exchange]:
    """The client LIA builds for a slot, whose provider answers ``wire`` to every request.

    Args:
        provider: LIA provider id.
        model: The model the slot names.
        wire: What every request is answered with.
        streaming: The client's own streaming flag, as the factory passes it.
        **slot: Further settings of the slot (``reasoning_effort``…).

    Yields:
        The client, and the bodies its provider received.
    """
    llm = _client(provider, model, streaming, tuple(sorted(slot.items())))
    exchange = Exchange(llm)

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        exchange.requests.append(body)
        if wire.end == "silent":
            raise httpx.ReadTimeout("nothing came back in time", request=request)
        if provider == "gemini":
            return _gemini(body, wire, stream="streamGenerateContent" in request.url.path)
        return _WIRES[provider](body, wire)

    base_url = "http://ollama.test" if provider == "ollama" else ""
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url=base_url) as http:
        _connect(provider, llm, http)
        yield exchange


def _connect(provider: str, llm: Any, http: httpx.AsyncClient) -> None:
    """Hand the transport to the SDK client LangChain holds, its settings untouched."""
    if provider == "gemini":
        llm.client._api_client._async_httpx_client = http
    elif provider in {"anthropic", "ollama"}:
        llm._async_client._client = http
    else:
        llm.root_async_client._client = http

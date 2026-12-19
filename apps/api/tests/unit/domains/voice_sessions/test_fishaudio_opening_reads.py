"""An opening reads the version, the agent and its recorded tools side by side (2026-12-16)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import httpx
import pytest

from src.domains.voice_sessions.fishaudio_workspace import FishAudioAgentNotReady, read_opening
from src.infrastructure.llm.providers.fishaudio_agents import (
    FishAudioAgentsClient,
    FishAudioAgentsError,
)
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor

pytestmark = pytest.mark.unit

AGENT = "a" * 32
BODY = {
    "name": "get_events_tool",
    "description": "Reads the agenda.",
    "tool_type": "client",
    "parameters": {"type": "object", "properties": {}, "required": []},
}

Handler = Callable[[httpx.Request], Awaitable[httpx.Response]]


def _client(handler: Handler) -> FishAudioAgentsClient:
    return FishAudioAgentsClient("sk-fish-test", transport=httpx.MockTransport(handler))


def _is_tool_read(request: httpx.Request) -> bool:
    return request.method == "GET" and "/tools/" in request.url.path


def _is_version_read(request: httpx.Request) -> bool:
    return request.method == "GET" and request.url.path.endswith("/versions")


async def test_the_tools_are_read_while_the_version_is() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    recorded = [vendor.add_tool(BODY)]
    tool_read = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        if _is_tool_read(request):
            tool_read.set()
        if _is_version_read(request):
            # Read one after the other, the tools would wait for this answer forever.
            await asyncio.wait_for(tool_read.wait(), timeout=2)
        return vendor(request)

    reads = await read_opening(_client(handler), AGENT, recorded, bodies=[BODY])

    assert reads.agent["agent_id"] == AGENT
    assert list(reads.served or {}) == recorded
    assert reads.published.config_hash


async def test_no_recorded_set_reads_no_tool() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)

    async def handler(request: httpx.Request) -> httpx.Response:
        return vendor(request)

    reads = await read_opening(_client(handler), AGENT, None)

    assert reads.served is None
    assert not any("/tools/" in path for path in vendor.paths("GET"))


async def test_an_agent_never_published_is_said_whatever_its_tools_answer() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT, published=False)
    tool_id = vendor.add_tool(BODY)
    vendor.refusals[("GET", f"/tools/{tool_id}")] = 500

    async def handler(request: httpx.Request) -> httpx.Response:
        if _is_version_read(request):
            await asyncio.sleep(0.05)  # the tool's refusal lands first
        return vendor(request)

    with pytest.raises(FishAudioAgentNotReady) as raised:
        await read_opening(_client(handler), AGENT, [tool_id], bodies=[BODY])
    assert raised.value.reason == "unpublished"


async def test_a_refused_version_cancels_the_reads_still_running() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    tool_id = vendor.add_tool(BODY)
    vendor.refusals[("GET", "/versions")] = 500
    cancelled = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        if _is_tool_read(request):
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled.set()
                raise
        return vendor(request)

    with pytest.raises(FishAudioAgentsError):
        await asyncio.wait_for(
            read_opening(_client(handler), AGENT, [tool_id], bodies=[BODY]), timeout=5
        )
    assert cancelled.is_set()

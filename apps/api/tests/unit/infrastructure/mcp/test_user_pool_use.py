"""The pool says when one of a server's tools answered a call (owner request 2026-12-18).

The list of personal servers sorts by « last used »: when LIA last called one of a server's
tools and the server ANSWERED — a result, or a tool error the server returned. A call that
never reached an answer (a transport failure, a timeout) and one refused unsent (a changed
declaration) is no use. The pool tells its port, installed by the composition root, which
stamps the row in a transaction of its own; the pool itself writes nothing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from src.infrastructure.mcp.catalogue_snapshot import build_snapshot
from src.infrastructure.mcp.rate_limit import (
    MCPDeclarationChangedError,
    MCPRateLimitError,
    MCPToolExecutionError,
)
from src.infrastructure.mcp.user_pool import UserMCPClientPool

pytestmark = pytest.mark.unit

SEARCH = {
    "name": "search",
    "description": "Search the notes",
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    "output_schema": None,
    "title": None,
    "annotations": None,
    "app_resource_uri": None,
    "app_visibility": None,
}


class Server:
    """One MCP session whose call answers, answers an error, or fails on the way."""

    def __init__(self, outcome: str) -> None:
        self.outcome = outcome

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if self.outcome == "transport":
            raise ConnectionError("reset by peer")
        failed = self.outcome == "tool_error"
        return SimpleNamespace(
            is_error=failed,
            content=[SimpleNamespace(text="no such note" if failed else "found")],
        )


class Bench:
    def __init__(self, outcome: str) -> None:
        self.server = Server(outcome)
        self.user_id, self.server_id = uuid4(), uuid4()
        self.answered: list[UUID] = []
        self.pool = UserMCPClientPool()
        self.pool._raise_if_cooling = AsyncMock()  # type: ignore[method-assign]
        self.pool._check_rate_limit = AsyncMock()  # type: ignore[method-assign]

        async def told(server_id: UUID) -> None:
            self.answered.append(server_id)

        self.pool.on_tool_answered = told
        self.pool.hydrate(
            user_id=self.user_id,
            server_id=self.server_id,
            url="https://notes.example/mcp",
            auth=None,
            timeout_seconds=30,
            extra_headers=None,
            snapshot=build_snapshot(
                tools=[SEARCH],
                configuration_fingerprint="cfg",
                discovered_at=datetime.now(UTC),
                generation=1,
            ),
            verified=True,
        )

    async def call(self) -> str:
        @asynccontextmanager
        async def ephemeral(*_: Any, **__: Any) -> AsyncIterator[Server]:
            yield self.server

        with patch("src.infrastructure.mcp.user_pool._ephemeral_client", ephemeral):
            return await self.pool.call_tool(
                self.user_id, self.server_id, "search", {"query": "tax"}
            )


async def test_an_answered_call_is_told_once() -> None:
    bench = Bench("result")

    assert await bench.call() == "found"

    assert bench.answered == [bench.server_id]


async def test_a_tool_error_the_server_returned_is_an_answer_too() -> None:
    bench = Bench("tool_error")

    with pytest.raises(MCPToolExecutionError):
        await bench.call()

    assert bench.answered == [bench.server_id]


async def test_a_call_that_never_reached_an_answer_is_no_use() -> None:
    bench = Bench("transport")

    with pytest.raises(Exception, match="reset by peer"):
        await bench.call()

    assert bench.answered == []


async def test_a_call_refused_unsent_is_no_use() -> None:
    bench = Bench("result")

    with (
        patch.object(
            bench.pool,
            "_execute_call_ephemeral",
            AsyncMock(side_effect=MCPDeclarationChangedError("incompatible")),
        ),
        pytest.raises(MCPDeclarationChangedError),
    ):
        await bench.pool.call_tool(bench.user_id, bench.server_id, "search", {"query": "tax"})

    assert bench.answered == []


async def test_a_server_s_too_many_requests_is_no_use_and_keeps_its_cooldown() -> None:
    # A subclass of the tool error: its own handler runs first, the use is never told.
    bench = Bench("result")
    bench.pool._cooldowns.record = AsyncMock()  # type: ignore[method-assign]

    with (
        patch.object(
            bench.pool,
            "_execute_call_ephemeral",
            AsyncMock(side_effect=MCPRateLimitError(30)),
        ),
        pytest.raises(MCPRateLimitError),
    ):
        await bench.pool.call_tool(bench.user_id, bench.server_id, "search", {"query": "tax"})

    assert bench.answered == []
    bench.pool._cooldowns.record.assert_awaited_once()


async def test_no_port_installed_changes_nothing_for_the_call() -> None:
    bench = Bench("result")
    bench.pool.on_tool_answered = None

    assert await bench.call() == "found"

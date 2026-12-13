"""Calls a model makes side by side drive ONE page: the frame runs them in turn (ADR-059).

LangGraph runs the calls of one model turn concurrently. On a single page, two fills at once
interleave their keystrokes and compute their changes from the same view; the page tools'
shared frame takes the session's action lock, so each call acts on the view the previous
one left.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langgraph.store.memory import InMemoryStore

from src.domains.agents.tools import browser_tool_support
from src.domains.agents.tools.output import UnifiedToolOutput
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


async def test_two_calls_made_side_by_side_act_in_turn() -> None:
    session = MagicMock(action_lock=asyncio.Lock(), lost=False)
    timeline: list[str] = []

    async def act(name: str) -> UnifiedToolOutput:
        timeline.append(f"{name} starts")
        await asyncio.sleep(0.01)
        timeline.append(f"{name} ends")
        return UnifiedToolOutput.action_success(message=name)

    async def first(_pool: object, _session: object) -> UnifiedToolOutput:
        return await act("first")

    async def second(_pool: object, _session: object) -> UnifiedToolOutput:
        return await act("second")

    runtime = make_tool_runtime(store=InMemoryStore())
    with patch.object(
        browser_tool_support,
        "get_browser_session",
        AsyncMock(return_value=(MagicMock(), session)),
    ):
        results = await asyncio.gather(
            browser_tool_support.run_page_tool(runtime, "browser_fill", first),
            browser_tool_support.run_page_tool(runtime, "browser_fill", second),
        )

    assert [result.message for result in results] == ["first", "second"]
    assert timeline == ["first starts", "first ends", "second starts", "second ends"]

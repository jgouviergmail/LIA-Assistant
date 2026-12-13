"""The browser task reads how its loop ended, never its text (ADR-303).

A browser run acts on a page: when it ends without an answer, its steps may
already have clicked or filled something. The failure therefore says how far it
got and where the page is, instead of reading as « nothing ran »; an answer the
budget cut says so in its structured data.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import StructuredTool

from src.core.config import settings
from src.domains.agents.tools.browser_tools import browser_task_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner import (
    BUDGET_EXHAUSTED_FIELD,
    ReactSubAgentResult,
    SubAgentOutcome,
)

_MODULE = "src.domains.agents.tools.browser_tools"


async def _browse(
    result: ReactSubAgentResult, session: MagicMock | None = None, window: int = 200_000
) -> UnifiedToolOutput:
    session = session or MagicMock(task_lock=asyncio.Lock())
    session.awaits_an_answer_of = MagicMock(return_value=False)  # no act awaits its person
    session.handed_over = None  # and it handed its page to nobody
    session.where = AsyncMock(return_value=("https://shop.example/cart", "Cart"))
    pool = MagicMock(update_session_redis=AsyncMock())
    runner = MagicMock(run=AsyncMock(return_value=result))
    config = SimpleNamespace(user_id=str(uuid4()), session_id="thread-1")
    with (
        patch(f"{_MODULE}.validate_runtime_config", return_value=config),
        patch(f"{_MODULE}.get_browser_session", AsyncMock(return_value=(pool, session))),
        patch(f"{_MODULE}.get_effective_context_window_for_slot", return_value=window),
        patch("src.domains.agents.tools.react_runner.ReactSubAgentRunner", return_value=runner),
    ):
        assert isinstance(browser_task_tool, StructuredTool)
        assert browser_task_tool.coroutine is not None
        output = await browser_task_tool.coroutine(task="Add the blue shirt to the cart")
    assert isinstance(output, UnifiedToolOutput)
    return output


@pytest.mark.unit
async def test_a_failed_run_says_how_far_it_got_and_where_the_page_is() -> None:
    output = await _browse(
        ReactSubAgentResult(
            final_message="",
            messages=[],
            iteration_count=3,
            outcome=SubAgentOutcome.ERROR,
            failure_kind="timeout",
        )
    )

    assert output.success is False
    assert output.error_code == "TIMEOUT"
    assert "after 3 step(s)" in output.message
    assert "https://shop.example/cart" in output.message


@pytest.mark.unit
async def test_a_closed_run_reports_and_says_its_budget_ended() -> None:
    output = await _browse(
        ReactSubAgentResult(
            final_message="The shirt is in the cart; checkout was not reached.",
            messages=[],
            iteration_count=6,
            closed_on_budget=True,
        )
    )

    assert output.success is True
    assert "checkout was not reached" in output.message
    assert output.structured_data[BUDGET_EXHAUSTED_FIELD] is True
    assert output.structured_data["url"] == "https://shop.example/cart"


@pytest.mark.unit
async def test_a_small_window_bounds_every_view_of_the_task() -> None:
    """ADR-286: one page view takes no more of the loop's window than any tool result."""
    session = MagicMock(task_lock=asyncio.Lock())
    answered = ReactSubAgentResult(final_message="Done.", messages=[], iteration_count=2)

    await _browse(answered, session=session, window=16_000)
    await _browse(answered, session=session, window=2_000_000)

    budgets = [call.kwargs["view_budget_tokens"] for call in session.begin_task.call_args_list]
    assert budgets == [
        int(16_000 * settings.react_tool_result_window_fraction),
        settings.browser_ax_tree_max_tokens,
    ]

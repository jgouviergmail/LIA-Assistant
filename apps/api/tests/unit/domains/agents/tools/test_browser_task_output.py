"""A browser task's result feeds the next step of a plan (M2, 2026-12-06).

Measured with the real ``ReferenceResolver``: the manifest announced the output ``content``
while ``structured_data`` carried only ``url``, ``title`` and ``task``, so a later step reading
``$steps.step_1.content`` failed. Every declared output now exists in the result.
"""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import StructuredTool

from src.core.config import settings
from src.domains.agents.browser.catalogue_manifests import browser_task_catalogue_manifest
from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.tools import browser_tools
from src.domains.agents.tools.react_runner import ReactSubAgentResult, SubAgentOutcome
from src.domains.agents.tools.react_runner_budget import tool_rounds_for

pytestmark = pytest.mark.unit

ANSWER = "Le modèle A coûte 49,99 € sur la boutique."


async def test_a_browser_task_hands_its_answer_to_the_next_step() -> None:
    session = MagicMock(task_lock=asyncio.Lock(), scope=MagicMock())
    session.awaits_an_answer_of = MagicMock(return_value=False)  # no act awaits its person
    session.handed_over = None  # and it handed its page to nobody
    session.where = AsyncMock(return_value=("https://shop.example/a", "Boutique"))
    pool = MagicMock(update_session_redis=AsyncMock())
    run = AsyncMock(
        return_value=ReactSubAgentResult(
            final_message=ANSWER, messages=[], outcome=SubAgentOutcome.ANSWERED
        )
    )
    config = SimpleNamespace(user_id=str(uuid4()), session_id="browser-output")
    with (
        patch.object(browser_tools, "validate_runtime_config", return_value=config),
        patch.object(browser_tools, "get_browser_session", AsyncMock(return_value=(pool, session))),
        patch("src.domains.agents.tools.react_runner.ReactSubAgentRunner.run", run),
    ):
        task = browser_tools.browser_task_tool
        assert isinstance(task, StructuredTool) and task.coroutine is not None
        result = await task.coroutine(task="Prix du modèle A")

    assert result.success is True
    data = result.structured_data
    assert data is not None
    declared = {output.path for output in browser_task_catalogue_manifest.outputs}
    assert declared <= set(data)
    resolved = ReferenceResolver().resolve_args(
        {"body": "Voici le prix : $steps.step_1.content"}, {"step_1": data}, None, None
    )
    assert ANSWER in resolved["body"]
    assert "<" not in data["content"]


def test_the_prompt_renders_with_the_loop_s_own_budget_and_the_open_page() -> None:
    """ADR-284: the budget the prompt states is the one the loop enforces, from the setting."""
    prompt_vars = browser_tools._browser_prompt_vars(None, "https://shop.example/a")
    rendered = load_prompt("browser_agent_prompt", version="v1").format(
        current_datetime="2026-12-06", **prompt_vars
    )

    rounds = tool_rounds_for(settings.browser_react_max_iterations)
    assert f"at most {rounds} rounds of tool calls" in rendered
    assert "https://shop.example/a" in rendered
    assert re.search(r"\{[a-z_]+\}", rendered) is None

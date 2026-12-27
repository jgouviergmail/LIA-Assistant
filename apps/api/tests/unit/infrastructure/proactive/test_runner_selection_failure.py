"""A task that could not select is a failure the runner names, never « no target ».

« No target » means the task looked and found nothing to say. A selection that
broke on the way — a model that did not answer, a source that raised — found
nothing out, and counting it as a skip is reading a failure as a success
(ADR-303). The task says so with a typed error; the runner files it apart.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.infrastructure.proactive.base import ProactiveSelectionError
from src.infrastructure.proactive.runner import ProactiveTaskRunner, RunnerStats

pytestmark = pytest.mark.unit


def _runner(select_target: AsyncMock) -> ProactiveTaskRunner:
    task = MagicMock()
    task.task_type = "interest"
    task.select_target = select_target
    return ProactiveTaskRunner(task=task, dispatcher=MagicMock())


async def _serve(runner: ProactiveTaskRunner) -> tuple[bool, RunnerStats]:
    stats = RunnerStats()
    account = SimpleNamespace(id=uuid4(), language="en")
    sent = await runner._serve_user(
        account, MagicMock(commit=AsyncMock()), stats, "proactive_interest_run"
    )
    return sent, stats


async def test_the_sweeps_reads_are_closed_before_the_selection_waits() -> None:
    """No transaction of the sweep stays open while a model decides or works (ADR-304).

    A selection waits on models for seconds, and a heartbeat's work for minutes: the
    session the sweep read its accounts with would sit idle in a transaction until the
    server ended it, and the dispatch that follows would fail on it.
    """
    db = MagicMock(commit=AsyncMock())
    seen: list[bool] = []

    async def _select(_user_id: object) -> None:
        seen.append(db.commit.await_count == 1)

    runner = _runner(AsyncMock(side_effect=_select))

    await runner._serve_user(SimpleNamespace(id=uuid4(), language="en"), db, RunnerStats(), "r")

    assert seen == [True]


async def test_a_selection_that_failed_is_filed_as_a_failure() -> None:
    runner = _runner(AsyncMock(side_effect=ProactiveSelectionError("decision")))

    sent, stats = await _serve(runner)

    assert sent is False
    assert stats.failure_reasons == {"selection_failed": 1}
    assert stats.skip_reasons == {}


async def test_a_task_with_nothing_to_say_is_still_a_skip() -> None:
    runner = _runner(AsyncMock(return_value=None))

    sent, stats = await _serve(runner)

    assert sent is False
    assert stats.skip_reasons == {"no_target": 1}
    assert stats.failure_reasons == {}

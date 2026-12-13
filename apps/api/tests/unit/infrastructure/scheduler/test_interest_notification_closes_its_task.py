"""The interest sweep closes what its task opened, whatever the sweep came to.

The task owns the search clients it opened for the accounts it served (their own
keys): left open at the end of a sweep, they were transports nobody ever closed.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.infrastructure.scheduler import interest_notification as module

pytestmark = pytest.mark.unit


class Task:
    def __init__(self) -> None:
        self.closed = 0

    async def close(self) -> None:
        self.closed += 1


class Lock:
    def __init__(self, *args: Any, acquired: bool = True) -> None:
        self.acquired = acquired

    async def __aenter__(self) -> Lock:
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False


@pytest.fixture
def sweep(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {"task": Task(), "outcome": SimpleNamespace(to_dict=lambda: {"ok": 1})}

    async def redis() -> object:
        return object()

    async def execute(**kwargs: Any) -> Any:
        if isinstance(seen["outcome"], Exception):
            raise seen["outcome"]
        return seen["outcome"]

    monkeypatch.setattr(module, "get_redis_cache", redis)
    monkeypatch.setattr(module, "SchedulerLock", Lock)
    monkeypatch.setattr(module, "InterestProactiveTask", lambda: seen["task"])
    monkeypatch.setattr(module, "execute_proactive_task", execute)
    return seen


async def test_a_sweep_that_ends_closes_its_task(sweep: dict[str, Any]) -> None:
    assert await module.process_interest_notifications() == {"ok": 1}
    assert sweep["task"].closed == 1


async def test_a_sweep_that_breaks_closes_its_task_too(sweep: dict[str, Any]) -> None:
    sweep["outcome"] = RuntimeError("the runner broke")
    with pytest.raises(RuntimeError):
        await module.process_interest_notifications()
    assert sweep["task"].closed == 1


async def test_a_sweep_another_worker_runs_opens_nothing(
    sweep: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "SchedulerLock", lambda *args: Lock(acquired=False))
    assert (await module.process_interest_notifications())["status"] == "skipped"
    assert sweep["task"].closed == 0

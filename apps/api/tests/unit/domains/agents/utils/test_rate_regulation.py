"""A tool's own rate window regulates a planned read, never refuses it (ADR-017 amendment 2026-12-13).

Production, 2026-12-07: a 06:30 routine reading web pages met the fetch tool's window
(10 calls a minute) and 11 of its reads were refused within one minute, the routine's
answer built on what remained. A read refused by its window BEFORE it ran is now run
again once a slot frees, the window consulted again, within one bound for all the waits
of a call.
"""

from __future__ import annotations

import asyncio
import heapq
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from redis.exceptions import RedisError

from src.core.constants import TOOL_RATE_LIMIT_MAX_WAIT_SECONDS_DEFAULT
from src.core.field_names import FIELD_REFUSED_BEFORE_RUN, FIELD_RETRY_AFTER_SECONDS
from src.core.tool_outcome import refusal_wait_of
from src.domains.agents.orchestration.parallel_executor import (
    StepResult,
    _execute_single_step_async,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType
from src.domains.agents.orchestration.step_results import _result_payload
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.utils import rate_limiting, rate_regulation
from src.domains.agents.utils.rate_limiting import rate_limit
from src.domains.agents.utils.rate_regulation import regulated_read, run_regulated
from src.domains.agents.web_fetch.catalogue_manifests import fetch_web_page_catalogue_manifest
from src.infrastructure.rate_limiting import tool_window
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit

_PARALLEL = "src.domains.agents.orchestration.parallel_executor"
_REGULATION = "src.domains.agents.utils.rate_regulation"
_SLEEP = f"{_REGULATION}.sleep"


def _window_refusal(wait: int = 14) -> UnifiedToolOutput:
    return rate_limiting._refusal(
        tool_name="web_fetch",
        max_calls=10,
        window_seconds=60,
        retry_after_seconds=wait,
        scope="user",
    )


class TestARefusalNamesItsWaitThroughOneDoor:
    def test_the_decorators_refusal_names_its_wait(self) -> None:
        refusal = _window_refusal()
        assert refusal.error_code == ToolErrorCode.RATE_LIMIT_EXCEEDED
        assert refusal_wait_of(refusal) == 14

    def test_the_step_payload_carries_it_to_the_step_runner(self) -> None:
        payload = _result_payload(_window_refusal(), {})
        assert refusal_wait_of(payload) == 14, "the pipeline reads the step's payload"

    def test_nothing_else_names_a_wait(self) -> None:
        provider_429 = UnifiedToolOutput.failure(
            message="busy",
            error_code="RATE_LIMIT_EXCEEDED",
            metadata={FIELD_RETRY_AFTER_SECONDS: 14},
        )
        assert refusal_wait_of(provider_429) is None, "a provider's 429 ran: not ours to replay"
        assert refusal_wait_of({"success": True, FIELD_REFUSED_BEFORE_RUN: True}) is None
        assert refusal_wait_of(None) is None
        assert refusal_wait_of(_result_payload(provider_429, {})) is None

    @pytest.mark.parametrize("wait", [0, -3, True, "14"])
    def test_a_wait_that_cannot_be_waited_is_none(self, wait: object) -> None:
        # Zero would loop at once: a refusal it names stands.
        payload = {
            "success": False,
            FIELD_REFUSED_BEFORE_RUN: True,
            FIELD_RETRY_AFTER_SECONDS: wait,
        }
        assert refusal_wait_of(payload) is None


class TestTheRunnerWaitsWithinItsBound:
    async def test_a_refused_read_runs_again_once_the_window_frees(self) -> None:
        outcomes = iter(["refused", "read"])
        attempts: list[str] = []

        async def attempt() -> str:
            attempts.append("run")
            return next(outcomes)

        with patch(_SLEEP, new=AsyncMock()) as slept:
            outcome = await run_regulated(
                attempt, lambda o: 14.0 if o == "refused" else None, budget_seconds=120
            )

        assert outcome == "read" and len(attempts) == 2
        slept.assert_awaited_once_with(14.0)

    async def test_past_its_bound_the_refusal_stands(self) -> None:
        async def attempt() -> str:
            return "refused"

        with patch(_SLEEP, new=AsyncMock()) as slept:
            outcome = await run_regulated(attempt, lambda _: 61.0, budget_seconds=120)

        assert outcome == "refused"
        assert slept.await_count == 1, "61 s fits once in 120, not twice"

    async def test_a_budget_of_zero_never_waits(self) -> None:
        async def attempt() -> str:
            return "refused"

        with patch(_SLEEP, new=AsyncMock()) as slept:
            assert await run_regulated(attempt, lambda _: 5.0, budget_seconds=0) == "refused"
        slept.assert_not_awaited()


class TestTheToolWindowIsSharedAndFallsBack:
    """ADR-017 decided one window for every worker, with a local fallback."""

    @pytest.fixture(autouse=True)
    def _clean(self) -> Any:
        tool_window.local_windows.clear()
        yield
        tool_window.use_shared_window(None)
        tool_window.local_windows.clear()

    async def test_a_call_is_counted_in_the_shared_window(self) -> None:
        shared = AsyncMock(return_value=None)
        tool_window.use_shared_window(shared)

        assert await tool_window.take_slot(("web_fetch", "u1"), 10, 60, 1000.0) is None
        shared.assert_awaited_once_with("tool_rate_limit:web_fetch:u1", 10, 60)
        assert not tool_window.local_windows, "the worker's own window was not used"

    async def test_redis_away_falls_back_to_the_workers_own_window(self) -> None:
        tool_window.use_shared_window(AsyncMock(side_effect=RedisError("down")))

        for second in range(2):
            assert await tool_window.take_slot(("web_fetch", "u1"), 2, 60, 1000.0 + second) is None
        wait = await tool_window.take_slot(("web_fetch", "u1"), 2, 60, 1010.0)

        assert wait == pytest.approx(50.0), "the bound holds per worker, never « admit all »"


def _step() -> ExecutionStep:
    return ExecutionStep(
        step_id="fetch",
        step_type=StepType.TOOL,
        agent_name="web_fetch_agent",
        tool_name="fetch_web_page_tool",
    )


def _refused() -> StepResult:
    return StepResult(
        step_id="fetch",
        step_type=StepType.TOOL,
        success=False,
        error_code=ToolErrorCode.RATE_LIMIT_EXCEEDED,
        result={"success": False, FIELD_REFUSED_BEFORE_RUN: True, FIELD_RETRY_AFTER_SECONDS: 14},
        execution_time_ms=0,
    )


def _read() -> StepResult:
    return StepResult(step_id="fetch", step_type=StepType.TOOL, success=True, execution_time_ms=0)


class TestThePipelineRunsAPlannedReadAgain:
    async def test_a_refused_read_step_is_run_again(self) -> None:
        tool_step = AsyncMock(side_effect=[_refused(), _read()])
        with (
            patch(f"{_PARALLEL}._execute_tool_step", new=tool_step),
            patch(f"{_REGULATION}.regulated_read", return_value=True),
            patch(_SLEEP, new=AsyncMock()),
        ):
            result = await _execute_single_step_async(_step(), {}, {}, 1, None)

        assert result.success and tool_step.await_count == 2

    async def test_a_tool_that_can_act_is_never_run_again(self) -> None:
        tool_step = AsyncMock(side_effect=[_refused(), _read()])
        with (
            patch(f"{_PARALLEL}._execute_tool_step", new=tool_step),
            patch(f"{_REGULATION}.regulated_read", return_value=False),
            patch(_SLEEP, new=AsyncMock()),
        ):
            result = await _execute_single_step_async(_step(), {}, {}, 1, None)

        assert not result.success and tool_step.await_count == 1


class TestOnlyAPureReadIsRunAgain:
    def test_the_tool_the_routine_was_refused_is_regulated(self) -> None:
        manifest = fetch_web_page_catalogue_manifest
        with patch(f"{_REGULATION}.available_manifest", return_value=manifest):
            assert regulated_read(manifest.name)

    def test_a_tool_that_can_act_or_that_nothing_declares_is_not(self) -> None:
        acting = replace(fetch_web_page_catalogue_manifest, mutation_policy="confirm")
        with patch(f"{_REGULATION}.available_manifest", return_value=acting):
            assert not regulated_read(acting.name)
        with patch(f"{_REGULATION}.available_manifest", return_value=None):
            assert not regulated_read("unknown_tool")
        assert not regulated_read(None)


class TestAFanOutCompletesWithinTheDefaultBound:
    """The default bound's claim, measured through the real decorator and runner.

    Reads over a window pass in rounds, one window (+1 s) apart: three one-minute
    windows let three times a tool's bound complete, and not one read more.
    """

    @pytest.fixture(autouse=True)
    def _clean(self) -> Any:
        tool_window.local_windows.clear()
        yield
        tool_window.local_windows.clear()

    async def _fan_out(self, reads: int, monkeypatch: pytest.MonkeyPatch) -> list[object]:
        clock = [1_000.0]
        wakes: list[tuple[float, int, asyncio.Future[None]]] = []
        monkeypatch.setattr(rate_limiting, "time", SimpleNamespace(time=lambda: clock[0]))

        async def virtual_sleep(delay: float) -> None:
            woken: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            heapq.heappush(wakes, (clock[0] + delay, len(wakes) + id(woken), woken))
            await woken

        monkeypatch.setattr(rate_regulation, "sleep", virtual_sleep)
        runtime = make_tool_runtime()

        @rate_limit(max_calls=10, window_seconds=60)
        async def fetch(runtime: object = None) -> str:
            return "page"

        async def regulated() -> object:
            return await run_regulated(
                lambda: fetch(runtime=runtime),
                refusal_wait_of,
                budget_seconds=TOOL_RATE_LIMIT_MAX_WAIT_SECONDS_DEFAULT,
            )

        enabled = SimpleNamespace(rate_limit_enabled=True)
        with patch("src.core.config.get_settings", return_value=enabled):
            tasks = [asyncio.create_task(regulated()) for _ in range(reads)]
            while not all(task.done() for task in tasks):
                for _ in range(20):  # every runnable read reaches its next wait
                    await asyncio.sleep(0)
                if wakes:
                    wake_at, _, woken = heapq.heappop(wakes)
                    clock[0] = max(clock[0], wake_at)
                    woken.set_result(None)
        return [task.result() for task in tasks]

    async def test_three_times_the_bound_completes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        results = await self._fan_out(30, monkeypatch)
        assert results == ["page"] * 30

    async def test_one_read_more_is_refused_past_the_bound(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        results = await self._fan_out(31, monkeypatch)
        refused = [result for result in results if result != "page"]
        assert len(refused) == 1 and refusal_wait_of(refused[0]) is not None

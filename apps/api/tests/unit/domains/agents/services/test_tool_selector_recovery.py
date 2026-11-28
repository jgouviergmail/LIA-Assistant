"""A selector the boot left unready recovers in the background (ADR-163 amendment 2026-11-26).

On 2026-11-25 one refusal at boot left three API workers of four without semantic
tool ranking for six hours: the boot tolerated the failure and nothing tried again.
"""

from __future__ import annotations

import asyncio

import pytest

from src.domains.agents.services.tool_selector_recovery import recover_tool_selector

pytestmark = pytest.mark.unit


class _Attempts:
    """Scripted attempts: each outcome is raised (an exception) or answered (a bool)."""

    def __init__(self, *outcomes: bool | Exception) -> None:
        self._outcomes = list(outcomes)
        self.calls = 0

    async def __call__(self) -> bool:
        self.calls += 1
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _Clock:
    """Records each wait instead of sleeping."""

    def __init__(self) -> None:
        self.waits: list[float] = []

    async def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)


def _no_jitter() -> float:
    return 1.0


async def _recover(
    attempts: _Attempts,
    clock: _Clock,
    *,
    first: float = 60.0,
    cap: float = 900.0,
    jitter: float = 1.0,
) -> None:
    await recover_tool_selector(
        attempts,
        first_wait_seconds=first,
        max_wait_seconds=cap,
        sleep=clock.sleep,
        jitter=lambda: jitter,
    )


async def test_a_failed_attempt_is_tried_again_after_a_doubled_wait() -> None:
    attempts = _Attempts(RuntimeError("429"), True)
    clock = _Clock()
    await _recover(attempts, clock)
    assert attempts.calls == 2
    # The first wait comes BEFORE the first attempt: the boot's own attempt failed.
    assert clock.waits == [60.0, 120.0]


async def test_the_wait_stops_growing_at_the_cap() -> None:
    attempts = _Attempts(*([RuntimeError("429")] * 4), True)
    clock = _Clock()
    await _recover(attempts, clock, cap=200.0)
    assert clock.waits == [60.0, 120.0, 200.0, 200.0, 200.0]


async def test_a_cap_below_the_first_wait_holds_every_wait_at_the_cap() -> None:
    attempts = _Attempts(RuntimeError("429"), True)
    clock = _Clock()
    await _recover(attempts, clock, cap=10.0)
    assert clock.waits == [10.0, 10.0]


async def test_the_jitter_scales_each_wait() -> None:
    attempts = _Attempts(RuntimeError("429"), True)
    clock = _Clock()
    await _recover(attempts, clock, jitter=0.5)
    assert clock.waits == [30.0, 60.0]


async def test_an_attempt_that_cannot_make_it_ready_ends_the_recovery() -> None:
    """No catalogue to embed: trying again would change nothing."""
    attempts = _Attempts(False)
    clock = _Clock()
    await _recover(attempts, clock)
    assert attempts.calls == 1


async def test_a_stopping_worker_cancels_the_recovery_while_it_waits() -> None:
    attempts = _Attempts(True)
    task = asyncio.create_task(
        recover_tool_selector(
            attempts, first_wait_seconds=3600.0, max_wait_seconds=3600.0, jitter=_no_jitter
        )
    )
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert attempts.calls == 0


async def test_a_stopping_worker_cancels_the_recovery_during_an_attempt() -> None:
    """The cancellation is never read as one more failed attempt to retry."""
    started = asyncio.Event()

    async def hanging_attempt() -> bool:
        started.set()
        await asyncio.Event().wait()
        return True

    async def no_wait(_seconds: float) -> None:
        return None

    task = asyncio.create_task(
        recover_tool_selector(
            hanging_attempt,
            first_wait_seconds=1.0,
            max_wait_seconds=1.0,
            sleep=no_wait,
            jitter=_no_jitter,
        )
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

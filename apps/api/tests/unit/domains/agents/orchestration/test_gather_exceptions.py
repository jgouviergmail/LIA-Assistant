"""An exception that escapes a step is that step's failure, and its alone.

A step turns the errors it knows into a failed result. One it does not know (a connector's
expired session, a library's own class) used to have three fates: an ordinary wave made it a
failure and offered the « Reconnect » notice, a loop's items run side by side lost both the
notice and the timeout's name, and a loop's items run one after the other brought the whole
plan down.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError
from structlog.testing import capture_logs

from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.tools.common import ToolErrorCode

pytestmark = pytest.mark.unit


class _SessionExpired(Exception):
    """An error no step knows how to turn into a failure."""


def _step(step_id: str, **fields: object) -> ExecutionStep:
    return ExecutionStep.model_validate(
        {
            "step_id": step_id,
            "step_type": StepType.TOOL,
            "agent_name": "mail_agent",
            "tool_name": "send_tool",
            **fields,
        }
    )


STEPS = [_step(f"mails_item_{position}") for position in range(3)]


async def _in_a_wave() -> list[pe.StepResult]:
    plan = ExecutionPlan(plan_id="p", user_id="u", session_id="s", steps=STEPS)
    with patch.object(pe, "_auto_save_wave_contexts", new=AsyncMock()):
        return await pe._execute_wave_parallel(
            next_wave={step.step_id for step in STEPS},
            steps_by_id={step.step_id: step for step in STEPS},
            completed_steps={},
            execution_plan=plan,
            config={},
            store=None,
            context={},
            current_wave_id=0,
            run_id="r",
        )


async def _in_a_loop(delay_ms: int) -> list[pe.StepResult]:
    results = await pe._execute_for_each_wave(
        expanded_steps=STEPS,
        original_step=_step(
            "mails", for_each="$steps.people.contacts", delay_between_items_ms=delay_ms
        ),
        completed_steps={},
        config={},
        store=None,
        context={},
        wave_id=0,
        run_id="r",
    )
    return results


async def _side_by_side() -> list[pe.StepResult]:
    return await _in_a_loop(0)


async def _one_after_the_other() -> list[pe.StepResult]:
    return await _in_a_loop(1)


Play = Callable[[], Awaitable[list[pe.StepResult]]]

EVERY_WAY = pytest.mark.parametrize("play", [_in_a_wave, _side_by_side, _one_after_the_other])


def _done(step: ExecutionStep) -> pe.StepResult:
    return pe.StepResult(
        step_id=step.step_id,
        step_type=StepType.TOOL,
        tool_name=step.tool_name,
        success=True,
        execution_time_ms=1,
        wave_id=0,
    )


def _second_one_raises(error: BaseException, finished: list[str]) -> Callable[..., object]:
    async def _run(*, step: ExecutionStep, **_: object) -> pe.StepResult:
        if step.step_id.endswith("_1"):
            raise error
        await asyncio.sleep(0.01)
        finished.append(step.step_id)
        return _done(step)

    return _run


@EVERY_WAY
@pytest.mark.parametrize(
    ("error", "code"),
    [
        (_SessionExpired("camille@example.org"), ToolErrorCode.INTERNAL_ERROR),
        (TimeoutError("too long"), ToolErrorCode.TIMEOUT),
    ],
)
async def test_the_others_run_and_the_failure_is_named(
    play: Play, error: Exception, code: ToolErrorCode
) -> None:
    with (
        patch.object(pe, "_execute_single_step_async", new=_second_one_raises(error, [])),
        patch.object(pe, "emit_connector_notice_for_exception") as notice,
        capture_logs() as logs,
    ):
        results = await play()

    assert [result.success for result in results] == [True, False, True]
    assert results[1].step_id == "mails_item_1"
    assert results[1].error_code == code
    # The person is offered to reconnect, however the step was run (ADR-134).
    notice.assert_called_once_with(error, tool_name="send_tool")
    # ADR-317: its class and its code, never its words.
    told = next(line for line in logs if line["event"] == "step_execution_exception")
    assert told["error_type"] == type(error).__name__
    assert told["error_code"] == code.value
    assert str(error) not in str(told)


@EVERY_WAY
async def test_a_cancellation_is_no_failure(play: Play) -> None:
    finished: list[str] = []
    cancelled = _second_one_raises(asyncio.CancelledError(), finished)
    with patch.object(pe, "_execute_single_step_async", new=cancelled):
        with pytest.raises(asyncio.CancelledError):
            await play()

    # Side by side, none of the others is left running behind the turn's back.
    assert finished in (["mails_item_0"], ["mails_item_0", "mails_item_2"])
    assert play is _one_after_the_other or len(finished) == 2


def test_a_result_is_never_rewritten() -> None:
    result = _done(STEPS[0])

    with pytest.raises(ValidationError):
        result.success = False  # type: ignore[misc]

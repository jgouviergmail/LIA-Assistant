"""What alone may pass the activity cooldown, and only for itself.

The activity cooldown keeps a notification from interrupting someone who is
writing to LIA. A departure advice cannot wait for the conversation to end: in a
simulation of the real gates (2026-12-08), someone writing four messages an hour
through the time before leaving lost 27 to 29 % of them, 66 % at eight, against
under 0.2 % once the advice passes — and the owner decided that it passes. Three
rules hold it in place:

- only a task that DECLARES an exemption is asked — nominally, never because a
  method happens to exist;
- the question is asked inside the pass's accounting and consultation register,
  because answering it reads the calendar and may call a paid API;
- the pass it admits is scoped: the task can tell, for this pass and this
  account only, that it was admitted past the activity cooldown.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.infrastructure.proactive.admission import (
    ExemptsActivityCooldown,
    admitted_past_activity,
)
from src.infrastructure.proactive.eligibility import (
    EligibilityChecker,
    EligibilityReason,
    EligibilityResult,
)
from src.infrastructure.proactive.runner import ProactiveTaskRunner, RunnerStats

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _ledger_stays_out_of_reach() -> Any:
    with patch(
        "src.domains.agents.effects.runtime._LEDGER.claim", new=AsyncMock(return_value=None)
    ):
        yield


class _Task(ExemptsActivityCooldown):
    """A task that declares an exemption, and records what it was asked.

    Not typed ``heartbeat``: the runner reads that task's delivery preference from
    the database, and this suite reaches none.
    """

    task_type = "exempting"

    def __init__(self, *, exempt: bool) -> None:
        self.exempt = exempt
        self.asked: list[Any] = []
        self.admitted_during_selection: bool | None = None

    async def exempts_from_activity_cooldown(self, user: Any) -> bool:
        self.asked.append(user)
        return self.exempt

    async def check_eligibility(self, *_: Any) -> bool:
        return True

    async def select_target(self, user_id: Any) -> None:
        self.admitted_during_selection = admitted_past_activity()
        return None


def _checker(reason: EligibilityReason | None) -> MagicMock:
    checker = MagicMock()
    checker.has_daily_bounds = False
    checker.check = AsyncMock(
        return_value=(
            EligibilityResult.success() if reason is None else EligibilityResult.failure(reason)
        )
    )
    return checker


async def _process(task: Any, reason: EligibilityReason | None) -> tuple[bool, RunnerStats]:
    runner = ProactiveTaskRunner(task=task, eligibility_checker=_checker(reason))
    stats = RunnerStats()
    user = MagicMock()
    user.id, user.language = uuid4(), "en"
    with patch(
        "src.domains.usage_limits.service.UsageLimitService.is_user_blocked_for_llm",
        new=AsyncMock(return_value=False),
    ):
        sent = await runner._process_user(user, AsyncMock(), stats)
    return sent, stats


class TestWhoIsAsked:
    async def test_a_task_that_declares_nothing_is_refused_as_before(self) -> None:
        task = MagicMock()
        task.task_type = "interest"
        task.select_target = AsyncMock()

        sent, stats = await _process(task, EligibilityReason.ACTIVITY_COOLDOWN)

        assert sent is False
        assert stats.skip_reasons == {"activity_cooldown": 1}
        task.select_target.assert_not_awaited()

    async def test_another_refusal_never_asks_for_an_exemption(self) -> None:
        task = _Task(exempt=True)

        _, stats = await _process(task, EligibilityReason.GLOBAL_COOLDOWN)

        assert task.asked == []
        assert stats.skip_reasons == {"global_cooldown": 1}

    async def test_an_open_pass_never_asks_either(self) -> None:
        task = _Task(exempt=True)

        await _process(task, None)

        assert task.asked == []
        assert task.admitted_during_selection is False


class TestWhatTheAnswerDoes:
    async def test_no_exemption_is_the_activity_cooldown(self) -> None:
        task = _Task(exempt=False)

        sent, stats = await _process(task, EligibilityReason.ACTIVITY_COOLDOWN)

        assert len(task.asked) == 1
        assert sent is False and stats.skip_reasons == {"activity_cooldown": 1}
        assert task.admitted_during_selection is None

    async def test_an_exemption_admits_the_pass_and_says_so_to_the_task(self) -> None:
        task = _Task(exempt=True)

        await _process(task, EligibilityReason.ACTIVITY_COOLDOWN)

        assert task.admitted_during_selection is True
        # Scoped to that pass: nothing leaks to whatever runs next.
        assert admitted_past_activity() is False

    async def test_the_question_is_asked_inside_the_pass_accounting(self) -> None:
        """Answering it reads a calendar and may call a paid API."""
        task = _Task(exempt=True)
        entered: list[str] = []
        real_spend = __import__(
            "src.infrastructure.proactive.runner", fromlist=["out_of_turn_spend"]
        ).out_of_turn_spend

        def _spend(*args: Any, **kwargs: Any) -> Any:
            entered.append("spend")
            return real_spend(*args, **kwargs)

        original = task.exempts_from_activity_cooldown

        async def _asked(user: Any) -> bool:
            entered.append("asked")
            return await original(user)

        task.exempts_from_activity_cooldown = _asked  # type: ignore[method-assign]
        with patch("src.infrastructure.proactive.runner.out_of_turn_spend", _spend):
            await _process(task, EligibilityReason.ACTIVITY_COOLDOWN)

        assert entered[:2] == ["spend", "asked"]


def test_the_scope_is_false_outside_any_pass() -> None:
    assert admitted_past_activity() is False


async def test_the_activity_cooldown_is_the_last_gate_the_checker_asks() -> None:
    """A refusal for it means every other gate passed: what an exemption rests on.

    Every gate of the checker is spied; with the person writing, each of them must
    have answered before the activity cooldown refused. A gate added after it would
    be skipped by every exemption, and fails here.
    """
    gates = {
        name
        for name in dir(EligibilityChecker)
        if name.startswith("_check_") and name != "_check_activity_cooldown"
    }
    checker = EligibilityChecker(
        task_type="probe",
        enabled_field="on",
        start_hour_field="start",
        end_hour_field="end",
        min_per_day_field="low",
        max_per_day_field="high",
        notification_model=object(),
        cross_type_models=[object()],
        activity_probe=AsyncMock(return_value=datetime.now(UTC)),
    )
    answered: list[str] = []

    def _spy(name: str) -> Any:
        def _record(*_: Any, **__: Any) -> EligibilityResult:
            answered.append(name)
            return EligibilityResult.success()

        original = getattr(EligibilityChecker, name)
        if inspect.iscoroutinefunction(original):
            return AsyncMock(side_effect=_record)
        return MagicMock(side_effect=_record)

    for name in gates:
        setattr(checker, name, _spy(name))
    user = MagicMock()
    user.id = uuid4()

    result = await checker.check(user, AsyncMock(), datetime.now(UTC))

    assert result.reason is EligibilityReason.ACTIVITY_COOLDOWN
    assert set(answered) == gates

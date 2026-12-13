"""A pass admitted while the person writes to LIA: the departure advice, and nothing else.

The owner decided (2026-12-08) that a departure advice passes the activity
cooldown: a conversation of four messages an hour used to swallow 27 to 29 % of
them. Four points hold the exception to its purpose:

- the heartbeat declares it for a TICK only — a wake or a moment carries a
  reason of its own, and the window of the advice is sized on ticks;
- the pass it admits is told so, and the decision reads it;
- the code withholds a notification that does not tell the advice (ADR-284);
- an ordinary pass is untouched.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.heartbeat import proactive_task as module
from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask
from src.domains.heartbeat.prompts import withhold_beyond_departure
from src.domains.heartbeat.schemas import HeartbeatContext, HeartbeatDecision, HeartbeatOutcome
from src.domains.moments.schemas import ServedMoment
from src.domains.push_channels.wake import WakePayload
from src.infrastructure.proactive.admission import admission_scope, exemption_for
from src.infrastructure.proactive.eligibility import EligibilityReason, EligibilityResult

pytestmark = pytest.mark.unit


def _notify(*sources: str) -> HeartbeatDecision:
    return HeartbeatDecision.model_validate(
        {
            "action": "notify",
            "reason": "a signal",
            "message_draft": "A draft.",
            "priority": "high",
            "sources_used": list(sources),
        }
    )


class TestWhoIsExempted:
    def test_the_heartbeat_declares_the_exemption_the_runner_asks_for(self) -> None:
        refused = EligibilityResult.failure(EligibilityReason.ACTIVITY_COOLDOWN)
        task = HeartbeatProactiveTask()

        assert exemption_for(task, refused) is task

    @pytest.mark.parametrize("due", [True, False])
    async def test_a_tick_is_exempted_when_a_departure_is_due(self, due: bool) -> None:
        user = SimpleNamespace(id=uuid4())

        with patch.object(module, "departure_due", AsyncMock(return_value=due)) as asked:
            exempted = await HeartbeatProactiveTask().exempts_from_activity_cooldown(user)

        assert exempted is due
        assert asked.await_args.args[:2] == (user.id, user)

    @pytest.mark.parametrize(
        "task",
        [
            HeartbeatProactiveTask(wake=MagicMock(spec=WakePayload)),
            HeartbeatProactiveTask(moment=MagicMock(spec=ServedMoment)),
        ],
        ids=["wake", "moment"],
    )
    async def test_a_wake_or_a_moment_is_never_exempted(self, task: HeartbeatProactiveTask) -> None:
        with patch.object(module, "departure_due", AsyncMock(return_value=True)) as asked:
            exempted = await task.exempts_from_activity_cooldown(SimpleNamespace(id=uuid4()))

        assert exempted is False
        asked.assert_not_awaited()


async def _context_seen_by_the_decision(*, admitted: bool) -> HeartbeatContext:
    """Run the real ``select_target`` and return the context the decision was given."""

    @asynccontextmanager
    async def _db() -> Any:
        account = SimpleNamespace(id=uuid4(), language="en", last_login=None)
        yield SimpleNamespace(get=AsyncMock(return_value=account))

    model = AsyncMock(return_value=(HeartbeatDecision(action="skip", reason="-"), 1, 1, 0, 0, ()))
    context = HeartbeatContext(calendar_events=[{"summary": "Sample", "start": "1", "end": "2"}])
    with (
        patch.object(module, "get_db_context", _db),
        patch.object(module, "last_seen_at", AsyncMock(return_value=None)),
        patch.object(module.ContextAggregator, "aggregate", AsyncMock(return_value=context)),
        patch.object(module, "get_heartbeat_decision", model),
        patch.object(HeartbeatProactiveTask, "_track_skip_tokens", AsyncMock()),
        admission_scope(past_activity=admitted),
    ):
        await HeartbeatProactiveTask().select_target(uuid4())
    seen: HeartbeatContext = model.await_args.args[0]
    return seen


class TestThePassItAdmits:
    async def test_the_decision_is_told_the_pass_is_for_the_departure_alone(self) -> None:
        seen = await _context_seen_by_the_decision(admitted=True)

        assert seen.departure_only is True
        assert "WRITING TO YOU NOW" in seen.to_prompt_context()

    async def test_an_ordinary_pass_is_told_nothing(self) -> None:
        seen = await _context_seen_by_the_decision(admitted=False)

        assert seen.departure_only is False
        assert "WRITING TO YOU NOW" not in seen.to_prompt_context()


class TestWhatItMaySay:
    def test_a_notification_that_does_not_tell_the_advice_is_withheld(self) -> None:
        withheld = withhold_beyond_departure(_notify("UNREAD_EMAILS"), departure_only=True)

        assert withheld.action == "skip"
        assert withheld.outcome is HeartbeatOutcome.WITHHELD_WHILE_WRITING

    def test_the_advice_passes_with_what_it_rests_on(self) -> None:
        decision = _notify("DEPARTURE_ADVICE", "UPCOMING_CALENDAR_EVENTS")

        assert withhold_beyond_departure(decision, departure_only=True) is decision

    def test_a_silence_stays_the_model_s_own(self) -> None:
        decision = HeartbeatDecision(action="skip", reason="-", skip_reason="nothing_notable")

        kept = withhold_beyond_departure(decision, departure_only=True)

        assert kept is decision and kept.outcome is HeartbeatOutcome.NOTHING_NOTABLE

    def test_an_ordinary_pass_withholds_nothing(self) -> None:
        decision = _notify("UNREAD_EMAILS")

        assert withhold_beyond_departure(decision, departure_only=False) is decision

    async def test_the_decision_door_applies_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.domains.heartbeat import prompts

        async def decide(**_: object) -> HeartbeatDecision:
            return _notify("UNREAD_EMAILS")

        monkeypatch.setattr(prompts, "sms_signal_current", AsyncMock(return_value=True))
        monkeypatch.setattr(
            "src.infrastructure.llm.get_llm", lambda slot: SimpleNamespace(model_name="m")
        )
        monkeypatch.setattr(
            "src.core.llm_config_helper.get_llm_config_for_agent",
            lambda *args: SimpleNamespace(provider="openai", model="m", context_window=128000),
        )
        monkeypatch.setattr(
            "src.infrastructure.llm.structured_output.get_structured_output", decide
        )

        decision, *_ = await prompts.get_heartbeat_decision(
            HeartbeatContext(departure_only=True), "en"
        )

        assert decision.outcome is HeartbeatOutcome.WITHHELD_WHILE_WRITING

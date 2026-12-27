"""The follow-up chips, written beside the answer (ADR-062 amendment 2026-12-26).

What the stream must be able to count on, whatever the call does: chips reach it only through
the settle, under the rules they always had; a late, failed, replaced or abandoned call shows
nothing, is closed (cancelled AND awaited), and is counted once; the call is filed with the
turn under way, never through the graph that has ended.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.constants import NODE_INITIATIVE
from src.domains.agents.services.streaming import followup_call as module
from src.domains.agents.services.streaming.followup_call import (
    FollowupChips,
    FollowupInputs,
    FollowupScope,
    PlannedCheck,
    discard_followups,
    planned_checks,
    reset_followup_calls,
    settle_followups,
    start_followup_call,
)
from src.domains.agents.services.streaming.followup_metadata import pop_turn_extras
from src.infrastructure.observability.metrics_initiative import (
    initiative_followup_calls_total,
    initiative_followups_total,
)

pytestmark = pytest.mark.unit

RUN = "run-followups"
TURN = SimpleNamespace(user_id="00000000-0000-4000-8000-000000000001", run_id=RUN)


def _inputs(
    *, suggestion: str | None = None, checks: tuple[PlannedCheck, ...] = ()
) -> FollowupInputs:
    return FollowupInputs(
        original_query="What do I have tomorrow?",
        execution_summary="[event] summary: Synthetic review; location: 12 Synthetic Street",
        memory_facts="No relevant memories.",
        user_interests="No known interests.",
        owner_identity="",
        language="en",
        timezone="Europe/Paris",
        checks=checks,
        suggestion=suggestion,
    )


def _outcome(name: str) -> float:
    return float(initiative_followup_calls_total.labels(outcome=name)._value.get())


def _chips_counted() -> float:
    return float(initiative_followups_total._value.get())


class _Callback:
    """Stands for the turn's token callback: records what it was filed with."""

    def __init__(self, tracker: object, run_id: str) -> None:
        self.tracker = tracker
        self.run_id = run_id


@pytest.fixture(autouse=True)
async def _clean() -> AsyncIterator[None]:
    yield
    await reset_followup_calls()
    pop_turn_extras(RUN)


@pytest.fixture
def model() -> Iterator[AsyncMock]:
    """The structured door, the slot's client and the turn's books, faked at the module."""
    door = AsyncMock(return_value=FollowupChips(followup_suggestions=[], motivation=None))
    tracker = MagicMock()
    tracker.get.return_value = TURN
    with (
        patch.object(module, "get_structured_output", door),
        patch.object(module, "get_llm", return_value=MagicMock()),
        patch.object(
            module, "get_llm_config_for_agent", return_value=SimpleNamespace(provider="anthropic")
        ),
        patch.object(module, "current_tracker", tracker),
        patch.object(module, "TokenTrackingCallback", _Callback),
    ):
        yield door


def _blocking(release: asyncio.Event) -> Any:
    async def answer(**_: object) -> FollowupChips:
        await release.wait()
        return FollowupChips(followup_suggestions=["Too late"], motivation="Late")

    return answer


class TestNothingStartsWithoutABook:
    async def test_outside_a_turn_no_call_starts(self, model: AsyncMock) -> None:
        nobody = MagicMock()
        nobody.get.return_value = None
        with patch.object(module, "current_tracker", nobody):
            await start_followup_call(RUN, _inputs())
            await settle_followups(RUN)
        model.assert_not_awaited()

    @pytest.mark.parametrize("run_id", ["", "unknown"])
    async def test_without_a_run_no_call_starts(self, model: AsyncMock, run_id: str) -> None:
        await start_followup_call(run_id, _inputs())
        model.assert_not_awaited()

    async def test_settling_a_run_without_a_call_is_a_no_op(self) -> None:
        await settle_followups(RUN)
        assert pop_turn_extras(RUN).followups == ()


class TestSettledChipsReachTheStream:
    async def test_chips_and_motivation_are_handed_over(self, model: AsyncMock) -> None:
        model.return_value = FollowupChips(
            followup_suggestions=["Show me the route", " show me the ROUTE ", "Text Claire"],
            motivation="Because your review is tomorrow",
        )
        rendered, counted = _outcome("rendered"), _chips_counted()

        await start_followup_call(RUN, _inputs())
        await settle_followups(RUN)

        extras = pop_turn_extras(RUN)
        assert extras.followups == ("Show me the route", "Text Claire")  # sanitized once
        assert extras.motivation == "Because your review is tomorrow"
        assert _outcome("rendered") == rendered + 1
        assert _chips_counted() == counted + 2

    async def test_a_motivation_without_a_proposal_is_never_shown(self, model: AsyncMock) -> None:
        model.return_value = FollowupChips(followup_suggestions=[], motivation="Because nothing")
        empty = _outcome("empty")

        await start_followup_call(RUN, _inputs())
        await settle_followups(RUN)

        assert pop_turn_extras(RUN).motivation is None
        assert _outcome("empty") == empty + 1

    async def test_a_motivation_stands_beside_the_suggestion_alone(self, model: AsyncMock) -> None:
        model.return_value = FollowupChips(followup_suggestions=[], motivation="Because Thursday")

        await start_followup_call(RUN, _inputs(suggestion="Shall I block travel time?"))
        await settle_followups(RUN)

        extras = pop_turn_extras(RUN)
        assert extras.followups == ()
        assert extras.motivation == "Because Thursday"


class TestWhatIsNotShownIsClosedAndCountedOnce:
    async def test_late_chips_are_dropped_and_their_call_cancelled(
        self, model: AsyncMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(module.settings, "initiative_followups_await_seconds", 0.05)
        release = asyncio.Event()
        model.side_effect = _blocking(release)
        late = _outcome("late")

        await start_followup_call(RUN, _inputs())
        held = module._pending[RUN].task
        await settle_followups(RUN)

        assert pop_turn_extras(RUN).followups == ()
        assert held.cancelled()
        assert _outcome("late") == late + 1
        assert RUN not in module._pending

    async def test_a_failed_call_shows_nothing_and_counts_once(self, model: AsyncMock) -> None:
        model.side_effect = RuntimeError("provider down")
        failed, empty, rendered = _outcome("failed"), _outcome("empty"), _outcome("rendered")

        await start_followup_call(RUN, _inputs())
        await settle_followups(RUN)

        assert pop_turn_extras(RUN).followups == ()
        assert _outcome("failed") == failed + 1
        assert (_outcome("empty"), _outcome("rendered")) == (empty, rendered)

    async def test_the_turn_scope_closes_a_call_the_stream_never_settled(
        self, model: AsyncMock
    ) -> None:
        release = asyncio.Event()
        model.side_effect = _blocking(release)
        discarded = _outcome("discarded")

        async with FollowupScope(RUN):
            await start_followup_call(RUN, _inputs())
            held = module._pending[RUN].task

        assert held.done() and held.cancelled()
        assert RUN not in module._pending
        assert _outcome("discarded") == discarded + 1
        assert pop_turn_extras(RUN).followups == ()

    async def test_the_scope_closes_a_call_on_the_turn_s_failure_too(
        self, model: AsyncMock
    ) -> None:
        release = asyncio.Event()
        model.side_effect = _blocking(release)

        with pytest.raises(ValueError, match="turn failed"):
            async with FollowupScope(RUN):
                await start_followup_call(RUN, _inputs())
                held = module._pending[RUN].task
                raise ValueError("turn failed")

        assert held.cancelled()

    async def test_a_later_evaluation_replaces_the_earlier_call(self, model: AsyncMock) -> None:
        release = asyncio.Event()
        asked: list[int] = []

        async def answer(**_: object) -> FollowupChips:
            asked.append(1)
            if len(asked) == 1:
                await release.wait()  # the first evaluation's call never finishes by itself
            return FollowupChips(followup_suggestions=["Second"])

        model.side_effect = answer
        discarded = _outcome("discarded")

        await start_followup_call(RUN, _inputs())
        first = module._pending[RUN].task
        await asyncio.sleep(0.01)  # the first call reaches the model and waits there
        await start_followup_call(RUN, _inputs())
        await settle_followups(RUN)

        assert asked == [1, 1]
        assert first.cancelled()
        assert _outcome("discarded") == discarded + 1
        assert pop_turn_extras(RUN).followups == ("Second",)

    async def test_discarding_a_finished_unshown_call_counts_it(self, model: AsyncMock) -> None:
        model.return_value = FollowupChips(followup_suggestions=["Never shown"])
        discarded = _outcome("discarded")

        await start_followup_call(RUN, _inputs())
        await asyncio.sleep(0)  # the call finishes
        await module._pending[RUN].task
        await discard_followups(RUN)

        assert _outcome("discarded") == discarded + 1
        assert pop_turn_extras(RUN).followups == ()

    async def test_the_turn_cancelled_while_waiting_takes_its_call_along(
        self, model: AsyncMock
    ) -> None:
        release = asyncio.Event()
        model.side_effect = _blocking(release)
        await start_followup_call(RUN, _inputs())
        held = module._pending[RUN].task

        waiter = asyncio.create_task(settle_followups(RUN))
        await asyncio.sleep(0.01)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter

        assert held.cancelled()

    async def test_the_registry_never_holds_more_than_its_bound(
        self, model: AsyncMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(module, "INITIATIVE_FOLLOWUP_CALLS_MAX_PENDING", 2)
        release = asyncio.Event()
        model.side_effect = _blocking(release)

        await start_followup_call("run-a", _inputs())
        oldest = module._pending["run-a"].task
        await start_followup_call("run-b", _inputs())
        await start_followup_call("run-c", _inputs())

        assert list(module._pending) == ["run-b", "run-c"]
        assert oldest.cancelled()


class TestTheCallIsFiledWithTheTurn:
    async def test_the_turn_s_own_callback_and_account_carry_it(self, model: AsyncMock) -> None:
        await start_followup_call(RUN, _inputs())
        await settle_followups(RUN)

        kwargs = model.await_args.kwargs
        (callback,) = kwargs["config"]["callbacks"]
        assert isinstance(callback, _Callback)
        assert (callback.tracker, callback.run_id) == (TURN, RUN)
        assert kwargs["user_id"] == TURN.user_id
        assert kwargs["schema"] is FollowupChips
        assert kwargs["node_name"] == NODE_INITIATIVE

    async def test_the_prompt_tells_the_checks_under_way_and_the_suggestion(
        self, model: AsyncMock
    ) -> None:
        checks = (PlannedCheck("get_route_tool", "Journey to the review"),)
        await start_followup_call(RUN, _inputs(suggestion="Shall I block it?", checks=checks))
        await settle_followups(RUN)

        rendered = "\n".join(
            str(message.content) for message in model.await_args.kwargs["messages"]
        )
        assert "- get_route_tool: Journey to the review" in rendered
        assert "Shall I block it?" in rendered
        assert "{" not in rendered.split("--- DYNAMIC CONTEXT", 1)[1].replace("{}", "")

    def test_nothing_under_way_and_no_suggestion_read_as_none(self) -> None:
        rendered = module._render(_inputs())
        dynamic = rendered.split("--- DYNAMIC CONTEXT", 1)[1]
        assert "<ChecksUnderWay>\nNone\n</ChecksUnderWay>" in dynamic
        assert "<Suggestion>\nNone\n</Suggestion>" in dynamic

    def test_planned_checks_keep_the_order_the_checks_run_in(self) -> None:
        actions = [
            SimpleNamespace(tool_name="get_route_tool", rationale="Journey"),
            SimpleNamespace(tool_name="get_weather_forecast_tool", rationale="Rain on arrival"),
        ]
        assert planned_checks(actions) == (
            PlannedCheck("get_route_tool", "Journey"),
            PlannedCheck("get_weather_forecast_tool", "Rain on arrival"),
        )

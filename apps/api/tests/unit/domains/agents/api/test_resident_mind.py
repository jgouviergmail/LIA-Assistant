"""The loop of a lived-in account's holder, on the agents' side of the port (spec 2026-12-22).

The resident's domain hands plain data: what it reads first, its gestures, a bound of steps,
and a question asked before every model call. The loop is the runner LIA's other loops use;
these tests drive its REAL graph with a scripted model, and hold the three things the plan
asked to be proven before that runner was kept: its calls are accounted with no parent turn,
a session ends on its rest with no further call, and each way a run ends has its own word.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_core.outputs import LLMResult
from pydantic import BaseModel, ConfigDict, Field

from src.core.config import settings
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.agents.api import resident_mind as module
from src.domains.agents.api.resident_mind import loop_bound_seconds, think
from src.domains.agents.effects.decisions import TurnDecision
from src.domains.agents.effects.models import DecisionOutcome
from src.domains.agents.tools import react_runner
from src.domains.resident.charter import charter_values
from src.infrastructure.resident.assistant_gateway import (
    Gesture,
    MindOutcome,
    MindReading,
    MindRun,
)
from tests.helpers.resident_mind import call, calls, script, words
from tests.helpers.scripted_model import ScriptedChatModel

pytestmark = pytest.mark.unit

_USER, _SESSION, _RUN = uuid4(), uuid4(), "resident_session_0"
_OPENING = "It is Sat 04 Apr 2026, 14:30."


class _Say(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(description="What is said.")
    times: int = Field(default=1, description="How many times.")


class _Stage:
    """Everything around the loop: what was billed, committed, asked, done and filed."""

    def __init__(self) -> None:
        self.events: list[str] = []
        self.said: list[_Say] = []
        self.decisions: list[TurnDecision] = []
        self.allowed: int | None = None  # how many calls may be made; None: any number
        self.opened: list[tuple[str, object, str]] = []
        self.hang: asyncio.Event | None = None

    async def may_go_on(self) -> bool:
        self.events.append("asked")
        if self.allowed is None:
            return True
        self.allowed -= 1
        return self.allowed >= 0

    async def say(self, given: _Say) -> str:
        self.said.append(given)
        self.events.append(f"said {given.text}")
        if self.hang is not None:
            await self.hang.wait()
        return f"LIA answered: {given.text}."

    async def commit(self) -> None:
        self.events.append("committed")


class _Billed(BaseCallbackHandler):
    """Stands for the ledger's callback: notes every model call it is told of."""

    def __init__(self, tracker: _Stage, run_id: str) -> None:
        assert run_id == _RUN
        self._stage = tracker

    def on_llm_end(self, response: LLMResult, **_: Any) -> None:
        self._stage.events.append("billed")


@pytest.fixture
def stage(monkeypatch: pytest.MonkeyPatch) -> _Stage:
    around = _Stage()

    @asynccontextmanager
    async def spend(run_id: str, user_id: object, label: str) -> AsyncIterator[_Stage]:
        around.opened.append((run_id, user_id, label))
        yield around

    async def file(decision: TurnDecision) -> None:
        around.decisions.append(decision)

    monkeypatch.setattr(module, "out_of_turn_spend", spend)
    monkeypatch.setattr(module, "TokenTrackingCallback", _Billed)
    monkeypatch.setattr(module, "record_decision_once", file)
    return around


def _played(monkeypatch: pytest.MonkeyPatch, model: ScriptedChatModel, window: int) -> None:
    asked_of: list[str] = []

    def get_llm(slot: str) -> ScriptedChatModel:
        asked_of.append(slot)
        return model

    monkeypatch.setattr(react_runner, "get_llm", get_llm)
    monkeypatch.setattr(react_runner, "get_effective_context_window_for_slot", lambda _: window)


async def _think(
    stage: _Stage,
    monkeypatch: pytest.MonkeyPatch,
    model: ScriptedChatModel,
    *,
    max_steps: int = 5,
    window: int = 1_000_000,
) -> MindReading:
    _played(monkeypatch, model, window)
    return await think(
        MindRun(
            user_id=_USER,
            session_id=_SESSION,
            run_id=_RUN,
            charter_values=charter_values(),
            opening=_OPENING,
            gestures=(Gesture("say", "Say something.", _Say, stage.say),),
            max_steps=max_steps,
            may_go_on=stage.may_go_on,
        )
    )


class TestWhatTheLoopReads:
    async def test_it_reads_the_charter_with_its_bounds_then_the_wake(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        model = script(words("rien"))

        await _think(stage, monkeypatch, model)

        first, second = model.sent[0]
        assert isinstance(first, SystemMessage)
        assert "You are an AI model." in first.text and "{" not in first.text
        assert f"at most {settings.resident_max_steps_per_session} steps" in first.text
        assert second.text == _OPENING

    async def test_a_gesture_is_made_with_its_arguments_and_what_it_answers_is_read(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        model = script(call("say", text="bonjour", times=2), words("fini"))

        await _think(stage, monkeypatch, model)

        assert stage.said == [_Say(text="bonjour", times=2)]
        answer = model.sent[1][-1]
        assert isinstance(answer, ToolMessage) and answer.text == "LIA answered: bonjour."

    async def test_an_argument_left_out_takes_its_declared_default(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _think(stage, monkeypatch, script(call("say", text="bonjour"), words("fini")))

        assert stage.said == [_Say(text="bonjour", times=1)]

    @pytest.mark.parametrize(
        "arguments", [{}, {"text": "a", "surprise": 1}, {"text": 3}], ids=["none", "more", "kind"]
    )
    async def test_arguments_outside_the_gestures_shape_run_nothing_and_are_told(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch, arguments: dict[str, Any]
    ) -> None:
        model = script(calls(("say", arguments)), words("fini"))

        reading = await _think(stage, monkeypatch, model)

        assert stage.said == []
        told = model.sent[1][-1]
        assert isinstance(told, ToolMessage) and "INVALID_INPUT" in told.text
        assert reading.replies == 2

    async def test_a_gesture_that_does_not_exist_is_told_and_the_loop_goes_on(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        model = script(call("fly", where="away"), words("fini"))

        reading = await _think(stage, monkeypatch, model)

        assert "say" in model.sent[1][-1].text  # the gestures that do exist are named
        assert (reading.replies, stage.said) == (2, [])


class TestBeforeEachCall:
    async def test_what_a_call_cost_is_the_accounts_before_the_next_is_asked_for(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _think(stage, monkeypatch, script(call("say", text="a"), words("fini")))

        assert stage.events == [
            *("committed", "asked", "billed", "said a"),
            *("committed", "asked", "billed"),
        ]

    async def test_a_no_ends_the_loop_with_no_further_call(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stage.allowed = 1
        model = script(call("say", text="a"))

        reading = await _think(stage, monkeypatch, model)

        assert reading == MindReading(MindOutcome.STOPPED, replies=1)
        assert len(model.sent) == 1 and stage.events.count("billed") == 1

    async def test_a_no_before_the_first_call_asks_the_model_nothing(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stage.allowed = 0

        reading = await _think(stage, monkeypatch, script())

        assert reading == MindReading(MindOutcome.STOPPED, replies=0)
        # No model spend, no turn: nothing is filed in the decision register.
        assert stage.decisions == []

    async def test_every_gesture_of_a_reply_is_made_before_it_is_asked_again(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stage.allowed = 1
        both = calls(("say", {"text": "a"}), ("say", {"text": "b"}))

        reading = await _think(stage, monkeypatch, script(both))

        assert [given.text for given in stage.said] == ["a", "b"]
        assert reading.outcome is MindOutcome.STOPPED


class TestHowItEnds:
    async def test_the_bound_of_steps_ends_it_and_no_closing_call_is_paid(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        model = script(*(call("say", text=str(n)) for n in range(3)))

        reading = await _think(stage, monkeypatch, model, max_steps=3)

        # Three replies, their three gestures made; nobody would read a fourth.
        assert reading == MindReading(MindOutcome.BOUND, replies=3)
        assert [given.text for given in stage.said] == ["0", "1", "2"]
        assert len(model.sent) == 3 and stage.events.count("asked") == 3

    async def test_one_step_is_one_reply_with_its_gestures(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reading = await _think(stage, monkeypatch, script(call("say", text="seule")), max_steps=1)

        assert reading == MindReading(MindOutcome.BOUND, replies=1)
        assert [given.text for given in stage.said] == ["seule"]

    async def test_what_its_model_can_hold_is_a_bound_too(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A small window: the loop ends before the call that would exceed it."""
        model = script(call("say", text="mot " * 4000))

        reading = await _think(stage, monkeypatch, model, window=4000)

        assert reading == MindReading(MindOutcome.BOUND, replies=1)

    @pytest.mark.parametrize("text", ["Je réfléchis.", ""])
    async def test_a_reply_with_no_gesture_ends_it(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch, text: str
    ) -> None:
        reading = await _think(stage, monkeypatch, script(words(text)))

        assert reading == MindReading(MindOutcome.NO_GESTURE, replies=1)

    async def test_a_reply_its_provider_declined_runs_none_of_its_gestures(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        declined = calls(("say", {"text": "a"}), stop_reason="refusal")

        reading = await _think(stage, monkeypatch, script(declined))

        assert reading == MindReading(MindOutcome.REFUSED, replies=1, error_code="refusal")
        assert stage.said == []

    @pytest.mark.parametrize(
        "verdict", [{"finish_reason": "length"}, {"stop_reason": "max_tokens"}]
    )
    async def test_a_reply_cut_while_it_was_making_a_gesture_makes_none(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch, verdict: dict[str, str]
    ) -> None:
        model = script(calls(("say", {"text": "a"}), **verdict))

        reading = await _think(stage, monkeypatch, model)

        assert reading == MindReading(MindOutcome.TRUNCATED, replies=1)
        assert stage.said == [] and len(model.sent) == 1

    async def test_words_cut_at_the_output_budget_are_said_cut(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reading = await _think(stage, monkeypatch, script(words("je…", finish_reason="length")))

        assert reading.outcome is MindOutcome.TRUNCATED

    async def test_a_call_that_failed_is_said_failed_with_its_kind(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        model = script(call("say", text="a"), TimeoutError("the provider's own words"))

        reading = await _think(stage, monkeypatch, model)

        assert (reading.outcome, reading.replies) == (MindOutcome.FAILED, 1)
        assert reading.error_code == "timeout"

    async def test_a_loop_longer_than_every_step_at_its_bound_is_cut(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(module, "loop_bound_seconds", lambda _: 0.05)
        stage.hang = asyncio.Event()

        # Bounded here too: a loop that lost its clock fails this test instead of hanging it.
        reading = await asyncio.wait_for(
            _think(stage, monkeypatch, script(call("say", text="a"))), timeout=10
        )

        assert reading == MindReading(MindOutcome.FAILED, replies=1, error_code="loop_timeout")

    def test_the_bound_is_every_step_at_its_own(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """One reply of the slot, then one turn, at each step: read from both, never a constant."""
        monkeypatch.setattr(settings, "resident_turn_timeout_seconds", 3000)
        call_seconds = llm_call_timeout_seconds("resident_mind")

        assert loop_bound_seconds(1) == call_seconds + 3000
        assert loop_bound_seconds(12) == 12 * (call_seconds + 3000)


class TestItsAccount:
    async def test_its_calls_are_accounted_to_the_account_with_no_parent_turn(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The first proof the plan asked for: the runner's calls carry the callbacks it is handed."""
        await _think(stage, monkeypatch, script(call("say", text="a"), words("fini")))

        assert stage.opened == [(_RUN, _USER, "resident_session")]
        assert stage.events.count("billed") == 2

    @pytest.mark.parametrize(
        ("replies", "outcome"),
        [
            ((call("say", text="a"),), DecisionOutcome.ANSWERED),
            ((words("rien"),), DecisionOutcome.ANSWERED),
            ((TimeoutError("x"),), DecisionOutcome.FAILED),
            ((calls(("say", {"text": "a"}), stop_reason="refusal"),), DecisionOutcome.FAILED),
            ((words("je…", finish_reason="length"),), DecisionOutcome.FAILED),
        ],
        ids=["bound", "words", "failed", "declined", "cut"],
    )
    async def test_a_session_files_one_decision_of_its_holder(
        self,
        stage: _Stage,
        monkeypatch: pytest.MonkeyPatch,
        replies: tuple[Any, ...],
        outcome: DecisionOutcome,
    ) -> None:
        await _think(stage, monkeypatch, script(*replies), max_steps=1)

        (decision,) = stage.decisions
        assert (decision.run_id, decision.user_id, decision.source) == (_RUN, _USER, "user")
        assert (decision.route, decision.outcome) == ("resident_session", outcome)

    async def test_a_cancelled_loop_files_an_interrupted_decision_and_raises(
        self, stage: _Stage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stage.hang = asyncio.Event()
        task = asyncio.create_task(_think(stage, monkeypatch, script(call("say", text="a"))))
        async with asyncio.timeout(5):
            while not stage.said:
                await asyncio.sleep(0.01)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        assert [one.outcome for one in stage.decisions] == [DecisionOutcome.INTERRUPTED]

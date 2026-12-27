"""Which of a person's facts a turn's answer should have in mind, judged by JEV.

Plan 2026-12-22, lot C. One request reads the message and the person's facts, one
condition per fact; the facts kept are ADDED to what the similarity search serves, never
taken from it. One usage carries it, off as shipped. Whatever fails, the turn gets
today's profile; what the judge did is counted for the day.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from structlog.testing import capture_logs

from src.core.config import settings
from src.core.config.agents import AgentsSettings
from src.core.constants import (
    JEV_MEMORY_SELECTION_FACT_MAX_CHARS,
    JEV_MEMORY_SELECTION_MAX_FACTS_CEILING,
    JEV_MEMORY_SELECTION_MAX_FACTS_DEFAULT,
    JEV_MEMORY_SELECTION_MESSAGE_MAX_CHARS,
)
from src.domains.agents.services import memory_selection
from src.domains.agents.services.memory_selection import (
    ADDED_FACTS,
    GATE,
    PASSING_FACTS_RECALLED,
    SAFETY_ALERTS,
    USAGE,
    fact_items,
    in_mind_question,
    read_selection,
    selection_state,
    turn_snapshot,
)
from src.domains.llm_config.jev_gates import gate
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_items import JudgedItem
from src.infrastructure.llm.typesafe_client import NoulAnswer
from tests.unit.domains.agents.services.memory_selection_harness import (
    CELLO,
    COFFEE,
    HIKE,
    LONG_FACT,
    MESSAGE,
    OFF,
    ON,
    SISTER,
    Judge,
    SelectionStage,
    account,
    fact,
    words,
)

pytestmark = pytest.mark.unit


def _attempt(
    probabilities: list[float], thresholds: dict[str, Decimal] | None = None
) -> DecisionAttempt:
    """A successful attempt answering the facts in their order."""
    nouls = {
        f"q_m{number:02d}": NoulAnswer(type="noul", noul=probability)
        for number, probability in enumerate(probabilities, start=1)
    }
    return DecisionAttempt(outcome="success", nouls=nouls, thresholds=thresholds or {})


class TestWhatIsAsked:
    def test_the_cap_is_a_bounded_setting(self) -> None:
        """The largest request the qualification measured bounds the setting."""
        assert settings.jev_memory_selection_max_facts <= JEV_MEMORY_SELECTION_MAX_FACTS_CEILING
        assert (
            AgentsSettings.model_fields["jev_memory_selection_max_facts"].default
            == JEV_MEMORY_SELECTION_MAX_FACTS_DEFAULT
        )
        with pytest.raises(ValidationError):
            AgentsSettings(
                jev_memory_selection_max_facts=JEV_MEMORY_SELECTION_MAX_FACTS_CEILING + 1
            )
        with pytest.raises(ValidationError):
            AgentsSettings(jev_memory_selection_max_facts=0)

    def test_the_question_is_the_qualified_wording(self) -> None:
        """Word for word the experiment's ``in_mind`` (``experiments/memory_selection``)."""
        from scripts.jev_practices.experiments.memory_selection import spec_of

        shipped = in_mind_question().filled(memory_key="m07")
        assert shipped.model_dump() == spec_of("in_mind", "m07")

    def test_the_state_is_the_measured_one(self) -> None:
        """The message and the facts by key, as the experiment built it: nothing else."""
        facts = [fact("She lives in Lyon"), fact("He plays the cello")]
        state = selection_state("Where does she live?", fact_items(facts))
        assert state == {
            "message": "Where does she live?",
            "memories": {"m01": "She lives in Lyon", "m02": "He plays the cello"},
        }

    def test_the_state_cuts_a_fact_and_the_message_at_the_measured_lengths(self) -> None:
        long_fact = fact("f" * (JEV_MEMORY_SELECTION_FACT_MAX_CHARS + 50))
        items = fact_items([long_fact])
        state = selection_state("m" * (JEV_MEMORY_SELECTION_MESSAGE_MAX_CHARS + 50), items)
        held = state["memories"]
        assert isinstance(held, dict)
        assert held["m01"] == "f" * JEV_MEMORY_SELECTION_FACT_MAX_CHARS
        assert state["message"] == "m" * JEV_MEMORY_SELECTION_MESSAGE_MAX_CHARS

    def test_a_fact_is_known_by_its_id_and_a_fact_without_words_is_not_asked(self) -> None:
        said, silent = fact("She lives in Lyon"), fact("")
        assert fact_items([said, silent]) == [JudgedItem(str(said.id), "She lives in Lyon")]


class TestReading:
    def test_the_reading_keeps_facts_at_the_threshold_most_probable_first(self) -> None:
        """The threshold is the operation's own: an administrator may have moved it."""
        facts = [fact(f"fact {number}") for number in range(4)]
        items = fact_items(facts)
        level = float(gate(USAGE, GATE).default)
        answers = [level, 0.99, level - 0.01, 0.80]

        shipped = read_selection(_attempt(answers), items)
        assert shipped is not None
        assert shipped.kept == (items[1].ref, items[3].ref, items[0].ref)
        assert shipped.probabilities == {
            item.ref: answer for item, answer in zip(items, answers, strict=True)
        }

        moved = read_selection(_attempt(answers, {GATE: Decimal("0.90")}), items)
        assert moved is not None and moved.kept == (items[1].ref,)

    def test_equal_probabilities_keep_the_order_the_facts_came_in(self) -> None:
        items = fact_items([fact("nearer"), fact("farther")])
        reading = read_selection(_attempt([0.9, 0.9]), items)
        assert reading is not None and reading.kept == (items[0].ref, items[1].ref)

    def test_a_sensitive_fact_is_read_like_any_other(self) -> None:
        """Owner decision 2026-12-22: the selection treats no memory apart; the profile's
        rendering is what handles a painful one at the answer."""
        painful = fact("Her father died in March", weight=-9, category="sensitivity")
        plain = fact("She lives in Lyon")
        items = fact_items([painful, plain])
        state = selection_state("How is she?", items)
        assert state["memories"] == {"m01": "Her father died in March", "m02": "She lives in Lyon"}
        reading = read_selection(_attempt([0.95, 0.10]), items)
        assert reading is not None and reading.kept == (str(painful.id),)

    def test_an_incomplete_answer_reads_as_none(self) -> None:
        items = fact_items([fact("a"), fact("b")])
        assert read_selection(_attempt([0.9]), items) is None

    @pytest.mark.parametrize("outcome", ["disabled", "timeout", "skipped", "unavailable"])
    def test_an_attempt_that_failed_reads_as_none(self, outcome: str) -> None:
        items = fact_items([fact("a")])
        assert read_selection(DecisionAttempt(outcome=outcome), items) is None


class TestTheTurnSwitch:
    async def test_a_turn_reads_its_switch_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        read = AsyncMock(return_value=ON)
        monkeypatch.setattr(memory_selection, "load_jev_snapshot", read)
        stage = SelectionStage(monkeypatch, [], Judge())
        stage.in_a_turn()

        first = await turn_snapshot()
        second = await turn_snapshot()

        assert first is second is ON and read.await_count == 1
        read.assert_awaited_once_with(USAGE)

    async def test_out_of_a_turn_each_call_reads(self, monkeypatch: pytest.MonkeyPatch) -> None:
        read = AsyncMock(return_value=OFF)
        monkeypatch.setattr(memory_selection, "load_jev_snapshot", read)
        SelectionStage(monkeypatch, [], Judge())

        await turn_snapshot()
        await turn_snapshot()

        assert read.await_count == 2

    async def test_two_builds_reading_together_share_the_first_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A switch moved between two reads of one turn reaches the next turn only."""
        answers = iter([OFF, ON])

        async def read(usage: JevUsage) -> JevSnapshot:
            await asyncio.sleep(0)
            return next(answers)

        monkeypatch.setattr(memory_selection, "load_jev_snapshot", read)
        stage = SelectionStage(monkeypatch, [], Judge())
        stage.in_a_turn()

        first, second = await asyncio.gather(turn_snapshot(), turn_snapshot())

        assert first is second and not first.requested

    async def test_a_switch_that_cannot_be_read_leaves_the_usage_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The read never raises: the builder would turn a raise into an empty profile."""
        monkeypatch.setattr(
            memory_selection, "load_jev_snapshot", AsyncMock(side_effect=RuntimeError("down"))
        )
        SelectionStage(monkeypatch, [], Judge())

        with capture_logs() as logs:
            snapshot = await turn_snapshot()

        assert not snapshot.requested
        assert [entry["event"] for entry in logs] == ["memory_selection_switch_unavailable"]


class TestAdding:
    async def test_every_fact_read_is_asked_and_the_unserved_ones_are_added(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The request is the qualified one: every fact read, the served ones too. A served
        fact the judge keeps is not added a second time."""
        judge = Judge({COFFEE.content: 0.97, SISTER.content: 0.93, CELLO.content: 0.05})
        stage = SelectionStage(monkeypatch, account(), judge)

        added = await stage.add(ON, [(COFFEE, 0.81)])

        assert added == [(SISTER, 0.55)]  # its similarity kept as its score
        assert stage.probabilities == {SISTER.content: 0.93}  # and what the judge said
        assert judge.words_asked() == words(account())
        assert judge.asked[0]["usage"] is USAGE and judge.asked[0]["snapshot"] is ON
        assert judge.asked[0]["state"]["message"] == MESSAGE
        assert stage.outcomes == [(USAGE, "judged")]
        assert stage.actions[0]["action"] == "selected"

    async def test_a_memory_past_the_cap_asks_the_nearest_only(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The setting bounds how many facts are read; the nearest are the ones read."""
        monkeypatch.setattr(settings, "jev_memory_selection_max_facts", 2)
        judge = Judge({SISTER.content: 0.9})
        stage = SelectionStage(monkeypatch, account(), judge)

        await stage.add(ON, [])

        assert stage.limits == [2]
        assert judge.words_asked() == [COFFEE.content, SISTER.content]

    async def test_facts_too_long_for_one_request_leave_the_farthest_out(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A request is cut to what the transport takes, never refused for its size."""
        facts = [(fact(f"{number} {LONG_FACT}"), 0.9 - number / 1000) for number in range(200)]
        judge = Judge()
        stage = SelectionStage(monkeypatch, facts, judge)

        await stage.add(ON, [])

        asked = judge.words_asked()
        assert 0 < len(asked) < len(facts)
        assert asked[0].startswith("0 ") and asked[-1].startswith(f"{len(asked) - 1} ")

    async def test_additions_never_pass_the_room_left(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        judge = Judge(
            {COFFEE.content: 0.70, SISTER.content: 0.95, CELLO.content: 0.80, HIKE.content: 0.65}
        )
        stage = SelectionStage(monkeypatch, account(), judge)

        with capture_logs() as logs:
            added = await stage.add(ON, [], room=2)

        assert words(added) == [SISTER.content, CELLO.content]  # the most probable first
        cut = [entry for entry in logs if entry["event"] == "memory_selection_cut"]
        assert [(entry["kept"], entry["room"]) for entry in cut] == [(4, 2)]

    async def test_no_room_asks_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        judge = Judge({SISTER.content: 0.9})
        stage = SelectionStage(monkeypatch, account(), judge)

        assert await stage.add(ON, [], room=0) == []
        assert judge.asked == [] and stage.events == []

    async def test_nothing_to_add_sends_no_request(self, monkeypatch: pytest.MonkeyPatch) -> None:
        judge = Judge()
        everything_served = SelectionStage(monkeypatch, account(), judge)
        assert await everything_served.add(ON, account()) == []
        an_empty_memory = SelectionStage(monkeypatch, [], judge)
        assert await an_empty_memory.add(ON, []) == []
        # Past the cap, the facts read are the nearest: all served, nothing could be added.
        monkeypatch.setattr(settings, "jev_memory_selection_max_facts", 1)
        the_one_read_is_served = SelectionStage(monkeypatch, account(), judge)
        assert await the_one_read_is_served.add(ON, [(COFFEE, 0.81)]) == []

        assert judge.asked == []
        assert everything_served.outcomes == [] and an_empty_memory.outcomes == []
        assert the_one_read_is_served.outcomes == []
        assert everything_served.tallies == []

    async def test_the_usage_switched_off_reads_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        judge = Judge({SISTER.content: 0.9})
        stage = SelectionStage(monkeypatch, account(), judge)

        assert await stage.add(OFF, []) == []
        assert stage.events == [] and judge.asked == []

    @pytest.mark.parametrize("outcome", ["failure", "timeout", "skipped"])
    async def test_a_failure_a_timeout_and_the_ceiling_add_nothing(
        self, monkeypatch: pytest.MonkeyPatch, outcome: str
    ) -> None:
        stage = SelectionStage(monkeypatch, account(), Judge(outcome=outcome))

        assert await stage.add(ON, []) == []
        assert stage.outcomes == [(USAGE, outcome)]
        assert stage.actions[0]["action"] == "fallback"
        assert stage.tallies == []

    async def test_an_unexpected_error_adds_nothing_and_raises_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        unreadable = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.9}))
        unreadable.candidates_error = RuntimeError("database down")
        assert await unreadable.add(ON, []) == []

        malformed = SelectionStage(monkeypatch, account(), Judge(error=ValueError("malformed")))
        assert await malformed.add(ON, []) == []

        incomplete = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.9}, drop=1))
        assert await incomplete.add(ON, []) == []
        assert incomplete.outcomes == [(USAGE, "unread")]

    async def test_an_error_of_its_own_code_adds_nothing_and_raises_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Whatever breaks around the judge — a bug of this module included — the profile
        the search built stays: a raise would empty it."""
        stage = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.9}))
        monkeypatch.setattr(
            memory_selection, "_judged_once", AsyncMock(side_effect=RuntimeError("bug"))
        )

        with capture_logs() as logs:
            assert await stage.add(ON, []) == []

        assert [entry["event"] for entry in logs] == ["memory_selection_failed"]

    async def test_a_bookkeeping_failure_keeps_the_additions(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stage = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.9}))

        async def broken(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("debug store down")

        monkeypatch.setattr(memory_selection, "record_action", broken)

        assert words(await stage.add(ON, [])) == [SISTER.content]

    async def test_a_cancellation_is_not_swallowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stage = SelectionStage(monkeypatch, account(), Judge(error=asyncio.CancelledError()))

        with pytest.raises(asyncio.CancelledError):
            await stage.add(ON, [])

    async def test_the_candidates_are_read_and_released_before_the_judge_is_asked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ADR-304: the read owns a short session (``nearest_facts``) that is closed when it
        returns; nothing is held while the provider answers."""
        stage = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.9}))

        await stage.add(ON, [])

        assert stage.events == ["candidates read", "judge asked"]

    async def test_the_spend_joins_the_turn_run(self, monkeypatch: pytest.MonkeyPatch) -> None:
        judge = Judge({SISTER.content: 0.9})
        stage = SelectionStage(monkeypatch, account(), judge)
        await stage.add(ON, [])
        assert judge.asked[0]["run_id"] == "turn-run"

        monkeypatch.setattr(memory_selection, "ambient_run_id", lambda: None)
        await stage.add(ON, [])
        own = judge.asked[1]["run_id"]
        assert own != "turn-run" and own.startswith("memory_selection_")


class TestWhatTheJudgeDidIsCounted:
    def test_the_tallies_are_the_ones_the_registry_declares(self) -> None:
        """A tally the registry entry does not name is not stored: both lists are one."""
        assert set(JEV_USAGES[USAGE].tallies) == {
            ADDED_FACTS,
            PASSING_FACTS_RECALLED,
            SAFETY_ALERTS,
        }

    async def test_a_judgement_is_counted_for_the_day_and_logged_in_counts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What the analysis made after the fact reads: the facts added, the passing ones
        whose fading is put off, whether the additions alone fired the safety directive —
        and a log line of the turn, never a word of a memory in either."""
        trip = fact("She leaves for Lisbon on the 3rd", pinned=False)
        grief = fact("Her father died in March", weight=-9, category="sensitivity")
        facts = [(COFFEE, 0.81), (trip, 0.44), (grief, 0.40), (CELLO, 0.31)]
        judge = Judge({COFFEE.content: 0.20, trip.content: 0.9, grief.content: 0.8})
        stage = SelectionStage(monkeypatch, facts, judge)

        with capture_logs() as logs:
            added = await stage.add(ON, [(COFFEE, 0.81)])

        assert words(added) == [trip.content, grief.content]
        assert stage.tallies == [(ADDED_FACTS, 2), (PASSING_FACTS_RECALLED, 1), (SAFETY_ALERTS, 1)]
        completed = [entry for entry in logs if entry["event"] == "memory_selection_completed"]
        assert len(completed) == 1
        line = completed[0]
        counts = {
            key: line[key]
            for key in (
                "read",
                "kept",
                "additions",
                "served_not_kept",
                "passing_recalled",
                "danger_from_additions",
            )
        }
        assert counts == {
            "read": 4,
            "kept": 2,
            "additions": 2,
            "served_not_kept": 1,
            "passing_recalled": 1,
            "danger_from_additions": True,
        }
        assert not any(isinstance(value, str) and "Lisbon" in value for value in line.values())

    async def test_the_counts_are_of_what_the_profile_really_gains(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A fact the judge keeps and the profile has no room for is not added: it is not
        counted as added, its fading is not put off, and it fires no directive."""
        trip = fact("She leaves for Lisbon on the 3rd", pinned=False)
        grief = fact("Her father died in March", weight=-9, category="sensitivity")
        facts = [(COFFEE, 0.81), (trip, 0.44), (grief, 0.40)]
        stage = SelectionStage(monkeypatch, facts, Judge({trip.content: 0.9, grief.content: 0.8}))

        with capture_logs() as logs:
            added = await stage.add(ON, [(COFFEE, 0.81)], room=1)

        assert words(added) == [trip.content]  # the most probable first
        assert stage.tallies == [(ADDED_FACTS, 1), (PASSING_FACTS_RECALLED, 1), (SAFETY_ALERTS, 0)]
        (line,) = [entry for entry in logs if entry["event"] == "memory_selection_completed"]
        assert (line["kept"], line["additions"], line["danger_from_additions"]) == (2, 1, False)

    async def test_a_painful_fact_the_profile_already_serves_is_no_alert_of_the_judge(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The alert counts the turns where the additions ALONE bring the profile into the
        sensitive zone. The profile is what the build serves — a memory of a person the
        turn designates included, which the nearest facts need not hold."""
        looked_up = fact("His brother is in hospital", weight=-8, category="sensitivity")
        grief = fact("Her father died in March", weight=-9, category="sensitivity")
        stage = SelectionStage(monkeypatch, [(grief, 0.40)], Judge({grief.content: 0.8}))

        added = await stage.add(ON, [(looked_up, 0.30)])

        assert words(added) == [grief.content]
        assert stage.tallies == [(ADDED_FACTS, 1), (PASSING_FACTS_RECALLED, 0), (SAFETY_ALERTS, 0)]

    async def test_a_directive_the_search_serves_does_not_weigh_on_the_alert(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The profile weighs facts alone (``memory_injection``): a directive among what is
        served, whatever weight it carries, is not what put the profile in the zone."""
        rule = fact("Never mention her ex", weight=-9, category="procedural")
        grief = fact("Her father died in March", weight=-9, category="sensitivity")
        stage = SelectionStage(monkeypatch, [(grief, 0.40)], Judge({grief.content: 0.8}))

        await stage.add(ON, [(rule, 0.50)])

        assert stage.tallies[-1] == (SAFETY_ALERTS, 1)

    async def test_an_error_while_counting_keeps_the_additions(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Whatever breaks in the count — its own code included — the profile keeps what
        the judge added."""
        stage = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.9}))
        monkeypatch.setattr(
            memory_selection,
            "compute_emotional_state",
            lambda _memories: (_ for _ in ()).throw(RuntimeError("bug")),
        )

        with capture_logs() as logs:
            assert words(await stage.add(ON, [])) == [SISTER.content]

        assert "memory_selection_tally_failed" in [entry["event"] for entry in logs]
        assert stage.tallies == []

    async def test_a_kept_fact_already_served_counts_for_no_addition(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stage = SelectionStage(monkeypatch, account(), Judge({COFFEE.content: 0.9}))

        assert await stage.add(ON, [(COFFEE, 0.81)]) == []
        assert stage.tallies == [(ADDED_FACTS, 0), (PASSING_FACTS_RECALLED, 0), (SAFETY_ALERTS, 0)]

    async def test_a_count_that_cannot_be_filed_keeps_the_additions(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stage = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.9}))

        def broken(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("statistics down")

        monkeypatch.setattr(memory_selection, "count_jev_tally", broken)

        with capture_logs() as logs:
            assert words(await stage.add(ON, [])) == [SISTER.content]

        assert "memory_selection_tally_failed" in [entry["event"] for entry in logs]


class TestOncePerTurn:
    async def test_a_turn_asks_once_whatever_builds_its_profile(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The prefetch, the ReAct setup, the response's completion: one request, and each
        build adds what the judge kept that it does not serve itself."""
        judge = Judge({SISTER.content: 0.93, CELLO.content: 0.85})
        stage = SelectionStage(monkeypatch, account(), judge)
        stage.in_a_turn()

        prefetch = await stage.add(ON, [(COFFEE, 0.81)])
        react_setup = await stage.add(ON, [(COFFEE, 0.81)])
        # The completion looked the sister up: the profile serves that fact already.
        completion = await stage.add(ON, [(COFFEE, 0.81), (SISTER, 0.78)])

        assert len(judge.asked) == 1 and stage.limits == [settings.jev_memory_selection_max_facts]
        assert words(prefetch) == words(react_setup) == [SISTER.content, CELLO.content]
        assert words(completion) == [CELLO.content]
        assert stage.outcomes == [(USAGE, "judged")]
        # Counted once, by the build that asked.
        assert [tally for tally, _amount in stage.tallies].count(ADDED_FACTS) == 1

    async def test_a_build_adds_a_kept_fact_the_asking_build_served_itself(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The judge's answer does not depend on which build asked: every fact read was
        asked, so a build that does not serve a kept fact adds it."""
        judge = Judge({COFFEE.content: 0.90, SISTER.content: 0.93})
        stage = SelectionStage(monkeypatch, account(), judge)
        stage.in_a_turn()

        asking = await stage.add(ON, [(COFFEE, 0.81)])
        later = await stage.add(ON, [])

        assert len(judge.asked) == 1
        assert words(asking) == [SISTER.content]
        assert words(later) == [SISTER.content, COFFEE.content]  # the most probable first

    async def test_two_builds_at_the_same_moment_wait_for_one_request(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answered = asyncio.Event()
        judge = Judge({SISTER.content: 0.93}, gate_open=answered)
        stage = SelectionStage(monkeypatch, account(), judge)
        stage.in_a_turn()

        both = asyncio.gather(stage.add(ON, []), stage.add(ON, []))
        for _ in range(5):
            await asyncio.sleep(0)
        answered.set()
        first, second = await both

        assert len(judge.asked) == 1
        assert words(first) == words(second) == [SISTER.content]
        # Two profiles gained the fact; the turn counts it once, by the build that asked.
        assert stage.tallies.count((ADDED_FACTS, 1)) == 1

    async def test_a_cancelled_build_takes_its_request_with_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The request lives in the task of the build that asks: a turn that is cancelled
        cancels it, so its spend is settled by the door before the turn closes its books.
        The builds waiting for it add nothing, and the turn asks no more."""
        never = asyncio.Event()
        judge = Judge({SISTER.content: 0.93}, gate_open=never)
        stage = SelectionStage(monkeypatch, account(), judge)
        context = stage.in_a_turn()

        asking = asyncio.create_task(stage.add(ON, []))
        waiting = asyncio.create_task(stage.add(ON, []))
        for _ in range(5):
            await asyncio.sleep(0)
        assert len(judge.asked) == 1  # the second build waits for the first one's request
        asking.cancel()

        with pytest.raises(asyncio.CancelledError):
            await asking
        assert await waiting == []
        assert await stage.add(ON, []) == []
        assert len(judge.asked) == 1
        assert context.memory_judgement.pending is None

    async def test_a_failed_judgement_is_not_asked_again_in_the_turn(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A provider that is down costs its timeout once a turn, not once a build."""
        judge = Judge(outcome="timeout")
        stage = SelectionStage(monkeypatch, account(), judge)
        stage.in_a_turn()

        assert await stage.add(ON, []) == []
        assert await stage.add(ON, []) == []

        assert len(judge.asked) == 1 and stage.outcomes == [(USAGE, "timeout")]

    async def test_out_of_a_turn_each_build_asks(self, monkeypatch: pytest.MonkeyPatch) -> None:
        judge = Judge({SISTER.content: 0.93})
        stage = SelectionStage(monkeypatch, account(), judge)

        await stage.add(ON, [])
        await stage.add(ON, [])

        assert len(judge.asked) == 2

    async def test_the_turn_holder_shows_counts_and_never_a_fact(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A repr reaches logs and tracebacks: it carries flags and a count, no word."""
        stage = SelectionStage(monkeypatch, account(), Judge({SISTER.content: 0.93}))
        context = stage.in_a_turn()

        await stage.add(ON, [])

        shown = repr(context.memory_judgement)
        assert "kept=1" in shown and "asked=True" in shown
        assert SISTER.content not in shown and "Camille" not in shown

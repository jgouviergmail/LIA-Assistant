"""How long each fact an extraction writes lasts (ADR-415, amended 2026-12-21).

One native decision per distinct fact answers first. Where it decides nothing (a
switched-off usage, a failure, an answer with no probability), what the extraction
stated of the fact stands; where nobody said anything, nothing is read and the fact is
born pinned. A directive is never asked about. What a passing fact became is judged too:
a plan that came true lasts.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.context import current_tracker
from src.domains.agents.services import memory_pin_judgement as module
from src.domains.llm_config.jev_gates import (
    GateKind,
    GateScope,
    gate,
    judged_scores,
    judgement_bucket,
    passes,
)
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.memories.models import Memory
from src.domains.memories.schemas import ExtractedMemory
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer, NoulQuestion

pytestmark = pytest.mark.unit

_OWNER = uuid4()
#: The declared threshold: a test reads it, so a requalified default moves no assertion.
_DEFAULT = float(gate(JevUsage.MEMORY_PIN, "lasting").default)


def _create(
    content: str, category: str = "personal", lifetime: str | None = None
) -> ExtractedMemory:
    return ExtractedMemory(action="create", content=content, category=category, lifetime=lifetime)


def _held(category: str = "event", *, pinned: bool = False) -> Memory:
    return Memory(id=uuid4(), content="A held fact.", category=category, pinned=pinned)


def _correct(held: Memory, content: str | None, **fields: Any) -> ExtractedMemory:
    return ExtractedMemory(action="update", memory_id=str(held.id), content=content, **fields)


async def _read(*actions: ExtractedMemory, held: Sequence[Memory] = ()) -> list[bool | None]:
    """The lifetimes the module reads, each held memory offered as the search returns it."""
    return await module.judge_lifetimes(
        _OWNER,
        "run-1",
        list(actions),
        passing=module.passing_facts([(memory, 0.9) for memory in held]),
        extraction_revision=0,
    )


def _answered(probability: float, **thresholds: str) -> DecisionAttempt:
    return DecisionAttempt(
        outcome="success",
        nouls={"selection": NoulAnswer(type="noul", noul=probability)},
        thresholds={key: Decimal(value) for key, value in thresholds.items()},
    )


@asynccontextmanager
async def _judging(native: AsyncMock, *, consent: int | None = 0) -> Any:
    @asynccontextmanager
    async def database() -> Any:
        yield MagicMock()

    with (
        patch.object(module, "choose_with_jev", native),
        patch.object(module, "record_action", AsyncMock()) as debug,
        patch.object(module, "count_jev_outcome") as counted,
        patch.object(module, "get_db_context", database),
        patch.object(module, "snapshot_extraction_consent", AsyncMock(return_value=consent)),
    ):
        yield debug, counted


class TestTheGate:
    def test_it_is_a_probability_reached_from_nothing_to_certainty(self) -> None:
        lasting = gate(JevUsage.MEMORY_PIN, "lasting")

        assert (lasting.kind, lasting.scope) == (GateKind.PROBABILITY, GateScope.EACH)
        # The whole range is offered; the qualified default is held in test_jev_gates.
        assert (lasting.minimum, lasting.maximum) == (Decimal("0.00"), Decimal("1.00"))
        assert lasting.minimum < lasting.default < lasting.maximum
        assert lasting.judges("selection", None)

    def test_the_threshold_is_inclusive_and_exact(self) -> None:
        lasting = gate(JevUsage.MEMORY_PIN, "lasting")

        assert passes(lasting, 0.35, Decimal("0.35"))
        assert not passes(lasting, 0.34, Decimal("0.35"))
        # The two ends the owner asked for: everything pinned, or next to nothing.
        assert passes(lasting, 0.0, Decimal("0.00"))
        assert not passes(lasting, 0.99, Decimal("1.00"))

    def test_a_judgement_is_counted_at_its_probability(self) -> None:
        lasting = gate(JevUsage.MEMORY_PIN, "lasting")
        answer = NoulAnswer(type="noul", noul=0.42)

        assert judged_scores(JevUsage.MEMORY_PIN, {}, {"selection": answer}) == [("lasting", 0.42)]
        assert judgement_bucket(lasting, 0.42) == 42


class TestTheQuestion:
    def test_it_is_one_condition_about_the_fact_and_its_category(self) -> None:
        question = module.pin_question()

        assert isinstance(question, NoulQuestion)
        assert "`memory`" in str(question.instructions)


class TestReadingALifetime:
    @pytest.mark.parametrize(
        ("probability", "lasting"),
        # At the declared default: reaching it lasts, one hundredth under it passes.
        [(0.99, True), (_DEFAULT, True), (round(_DEFAULT - 0.01, 2), False), (0.0, False)],
    )
    async def test_a_decided_answer_is_the_reading(self, probability: float, lasting: bool) -> None:
        native = AsyncMock(return_value=_answered(probability))
        async with _judging(native) as (debug, counted):
            read = await _read(_create("I was born in March."))

        assert read == [lasting]
        assert native.await_args.kwargs["state"] == {
            "memory": "I was born in March.",
            "category": "personal",
        }
        assert native.await_args.kwargs["usage"] is JevUsage.MEMORY_PIN
        assert (native.await_args.kwargs["user_id"], native.await_args.kwargs["run_id"]) == (
            _OWNER,
            "run-1",
        )
        assert isinstance(native.await_args.kwargs["question"], NoulQuestion)
        assert debug.await_args.kwargs["action"] == "selected"
        assert debug.await_args.kwargs["target"] == (
            "memory_born_pinned" if lasting else "memory_born_unpinned"
        )
        counted.assert_called_once_with(JevUsage.MEMORY_PIN, "lasting" if lasting else "passing")

    @pytest.mark.parametrize(
        ("threshold", "probability", "lasting"),
        [("0.00", 0.0, True), ("1.00", 0.99, False), ("1.00", 1.0, True), ("0.60", 0.5, False)],
    )
    async def test_the_operation_s_frozen_threshold_decides(
        self, threshold: str, probability: float, lasting: bool
    ) -> None:
        native = AsyncMock(return_value=_answered(probability, lasting=threshold))
        async with _judging(native):
            assert await _read(_create("A fact.")) == [lasting]

    @pytest.mark.parametrize("probability", [0.0, 0.99])
    @pytest.mark.parametrize("stated", ["lasting", "passing"])
    async def test_a_decided_answer_wins_over_what_the_extraction_stated(
        self, probability: float, stated: str
    ) -> None:
        async with _judging(AsyncMock(return_value=_answered(probability))):
            assert await _read(_create("A fact.", lifetime=stated)) == [probability > _DEFAULT]


class TestNothingDecided:
    """The judge is optional: without it, the extraction's own statement stands."""

    @pytest.mark.parametrize(
        "outcome", ["disabled", "missing_key", "timeout", "invalid_response", "unavailable"]
    )
    @pytest.mark.parametrize(
        ("stated", "lasting"), [("passing", False), ("lasting", True), (None, None)]
    )
    async def test_an_undecided_attempt_leaves_the_statement(
        self, outcome: str, stated: str | None, lasting: bool | None
    ) -> None:
        native = AsyncMock(return_value=DecisionAttempt(outcome=outcome))
        async with _judging(native) as (debug, counted):
            read = await _read(_create("A trip in April.", lifetime=stated))

        assert read == [lasting]
        # What the judge did is counted as what it did, whoever answered in the end, and
        # its trace claims no pin: the extraction's word decides the one the fact takes.
        assert debug.await_args.kwargs["action"] == "fallback"
        assert debug.await_args.kwargs["target"] == "extraction_lifetime_unchanged"
        counted.assert_called_once_with(JevUsage.MEMORY_PIN, outcome)

    async def test_a_success_without_a_probability_decides_nothing(self) -> None:
        native = AsyncMock(return_value=DecisionAttempt(outcome="success"))
        async with _judging(native) as (_debug, counted):
            read = await _read(_create("A fact."), _create("A trip.", lifetime="passing"))

        assert read == [None, False]
        assert {call.args for call in counted.call_args_list} == {
            (JevUsage.MEMORY_PIN, "uncertain")
        }

    async def test_a_failing_call_decides_nothing_and_never_raises(self) -> None:
        native = AsyncMock(side_effect=RuntimeError("provider down"))
        async with _judging(native) as (_debug, counted):
            assert await _read(_create("A fact.")) == [None]

        counted.assert_called_once_with(JevUsage.MEMORY_PIN, "unavailable")

    async def test_nothing_is_asked_once_consent_is_withdrawn(self) -> None:
        native = AsyncMock(return_value=_answered(0.0))
        async with _judging(native, consent=None):
            assert await _read(_create("A fact.")) == [None]

        native.assert_not_awaited()


class TestWhatIsAskedAbout:
    async def test_a_directive_is_never_asked_about_and_states_nothing(self) -> None:
        native = AsyncMock(return_value=_answered(0.0))
        async with _judging(native):
            read = await _read(
                _create("Answer me in short sentences.", "procedural", lifetime="passing")
            )

        native.assert_not_awaited()
        assert read == [None]

    async def test_each_distinct_fact_is_asked_about_once(self) -> None:
        native = AsyncMock(return_value=_answered(0.0))
        async with _judging(native):
            read = await _read(
                _create("A trip in April."),
                _create("A trip in April."),
                ExtractedMemory(action="delete", memory_id=str(uuid4())),
            )

        assert native.await_count == 1
        assert read == [False, False, None]

    async def test_nothing_to_decide_asks_nothing_and_opens_no_session(self) -> None:
        native = AsyncMock(return_value=_answered(0.0))
        with patch.object(module, "get_db_context", side_effect=AssertionError("opened")):
            read = await module.judge_lifetimes(
                _OWNER,
                "run-1",
                [ExtractedMemory(action="delete", memory_id=str(uuid4()))],
                passing={},
                extraction_revision=0,
            )

        native.assert_not_awaited()
        assert read == [None]


class TestWhatAPassingFactBecame:
    """« I am taking my driving test » then « I passed »: the correction may last."""

    async def test_the_correction_of_a_passing_fact_is_judged_as_a_birth(self) -> None:
        exam = _held("event")
        native = AsyncMock(return_value=_answered(0.95))
        async with _judging(native):
            read = await _read(_correct(exam, "I have had my licence since May."), held=[exam])

        assert read == [True]
        # Its category is the one the successor will carry.
        assert native.await_args.kwargs["state"] == {
            "memory": "I have had my licence since May.",
            "category": "event",
        }

    async def test_a_category_the_correction_states_is_the_one_judged(self) -> None:
        search = _held("event")
        native = AsyncMock(return_value=_answered(0.95))
        async with _judging(native):
            await _read(_correct(search, "I am an accountant.", category="personal"), held=[search])

        assert native.await_args.kwargs["state"]["category"] == "personal"

    async def test_undecided_its_own_statement_stands(self) -> None:
        exam = _held("event")
        native = AsyncMock(return_value=DecisionAttempt(outcome="disabled"))
        async with _judging(native):
            read = await _read(
                _correct(exam, "I have had my licence since May.", lifetime="lasting"),
                _correct(exam, "My driving test is now in June.", lifetime="passing"),
                _correct(exam, "My driving test is now in July."),
                held=[exam],
            )

        assert read == [True, False, None]

    @pytest.mark.parametrize("pinned", [True, False])
    async def test_nothing_is_paid_for_a_correction_that_decides_no_pin(self, pinned: bool) -> None:
        # A pinned fact keeps its pin whatever is read, and a correction with no new
        # words changes nothing of what the fact says; an id nothing holds is unknown.
        held = _held("personal", pinned=pinned)
        silent = _correct(held, None, importance=0.4, lifetime="lasting")
        reworded = _correct(held, "I work at a library.", lifetime="passing")
        unknown = _correct(_held(), "Somebody else's.", lifetime="lasting")
        native = AsyncMock(return_value=_answered(0.95))
        async with _judging(native):
            read = await _read(*([reworded] if pinned else []), silent, unknown, held=[held])

        native.assert_not_awaited()
        assert set(read) == {None}

    async def test_a_passing_fact_corrected_into_a_directive_is_not_asked_about(self) -> None:
        held = _held("personal")
        native = AsyncMock(return_value=_answered(0.0))
        async with _judging(native):
            read = await _read(
                _correct(held, "Always answer in English.", category="procedural"), held=[held]
            )

        native.assert_not_awaited()
        assert read == [None]


class TestTheLedger:
    async def test_the_call_owns_its_ledger_and_names_a_run_when_none_is_given(self) -> None:
        seen: list[object] = []

        async def native(**kwargs: Any) -> DecisionAttempt:
            seen.append(current_tracker.get())
            seen.append(kwargs["run_id"])
            return _answered(0.9)

        ambient = MagicMock()
        token = current_tracker.set(ambient)
        try:
            async with _judging(AsyncMock(side_effect=native)):
                await module.judge_lifetimes(
                    _OWNER, None, [_create("A fact.")], passing={}, extraction_revision=0
                )
            assert current_tracker.get() is ambient
        finally:
            current_tracker.reset(token)

        assert seen[0] is None
        assert isinstance(seen[1], str) and seen[1].startswith("jev_memory_pin_")

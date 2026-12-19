"""A fact the extraction learns is judged lasting or passing before it is written (ADR-415).

The judgement is one native decision per distinct fact. It can only LOWER a pin, and only
on a decided answer: a directive is never asked about, and a switched-off usage, a failure
or a withdrawn consent leaves every fact pinned.
"""

from __future__ import annotations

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
from src.domains.memories.schemas import ExtractedMemory
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer, NoulQuestion

pytestmark = pytest.mark.unit

_OWNER = uuid4()
#: The declared threshold: a test reads it, so a requalified default moves no assertion.
_DEFAULT = float(gate(JevUsage.MEMORY_PIN, "lasting").default)


def _create(content: str, category: str = "personal") -> ExtractedMemory:
    return ExtractedMemory(action="create", content=content, category=category)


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


class TestJudgingBirths:
    @pytest.mark.parametrize(
        ("probability", "pinned"),
        # At the declared default: reaching it pins, one hundredth under it does not.
        [(0.99, True), (_DEFAULT, True), (round(_DEFAULT - 0.01, 2), False), (0.0, False)],
    )
    async def test_a_decided_answer_sets_the_pin(self, probability: float, pinned: bool) -> None:
        native = AsyncMock(return_value=_answered(probability))
        async with _judging(native) as (debug, counted):
            pins = await module.judge_births(
                _OWNER, "run-1", [_create("I was born in March.")], extraction_revision=0
            )

        assert pins.pin_of("I was born in March.", "personal") is pinned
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
        counted.assert_called_once_with(JevUsage.MEMORY_PIN, "lasting" if pinned else "passing")

    @pytest.mark.parametrize(
        ("threshold", "probability", "pinned"),
        [("0.00", 0.0, True), ("1.00", 0.99, False), ("1.00", 1.0, True), ("0.60", 0.5, False)],
    )
    async def test_the_operation_s_frozen_threshold_decides(
        self, threshold: str, probability: float, pinned: bool
    ) -> None:
        native = AsyncMock(return_value=_answered(probability, lasting=threshold))
        async with _judging(native):
            pins = await module.judge_births(
                _OWNER, "run-1", [_create("A fact.")], extraction_revision=0
            )

        assert pins.pin_of("A fact.", "personal") is pinned

    @pytest.mark.parametrize(
        "outcome", ["disabled", "missing_key", "timeout", "invalid_response", "unavailable"]
    )
    async def test_an_undecided_attempt_keeps_the_pin(self, outcome: str) -> None:
        native = AsyncMock(return_value=DecisionAttempt(outcome=outcome))
        async with _judging(native) as (debug, counted):
            pins = await module.judge_births(
                _OWNER, "run-1", [_create("A trip in April.")], extraction_revision=0
            )

        assert pins.pin_of("A trip in April.", "personal") is True
        assert debug.await_args.kwargs["action"] == "fallback"
        counted.assert_called_once_with(JevUsage.MEMORY_PIN, outcome)

    async def test_a_success_without_a_probability_keeps_the_pin(self) -> None:
        native = AsyncMock(return_value=DecisionAttempt(outcome="success"))
        async with _judging(native) as (_debug, counted):
            pins = await module.judge_births(
                _OWNER, "run-1", [_create("A fact.")], extraction_revision=0
            )

        assert pins.pin_of("A fact.", "personal") is True
        counted.assert_called_once_with(JevUsage.MEMORY_PIN, "uncertain")

    async def test_a_failing_call_keeps_the_pin_and_never_raises(self) -> None:
        native = AsyncMock(side_effect=RuntimeError("provider down"))
        async with _judging(native) as (_debug, counted):
            pins = await module.judge_births(
                _OWNER, "run-1", [_create("A fact.")], extraction_revision=0
            )

        assert pins.pin_of("A fact.", "personal") is True
        counted.assert_called_once_with(JevUsage.MEMORY_PIN, "unavailable")

    async def test_a_directive_is_never_asked_about(self) -> None:
        native = AsyncMock(return_value=_answered(0.0))
        async with _judging(native):
            pins = await module.judge_births(
                _OWNER,
                "run-1",
                [_create("Answer me in short sentences.", "procedural")],
                extraction_revision=0,
            )

        native.assert_not_awaited()
        assert pins.pin_of("Answer me in short sentences.", "procedural") is True

    async def test_only_what_is_created_is_judged_and_each_fact_once(self) -> None:
        native = AsyncMock(return_value=_answered(0.0))
        actions = [
            _create("A trip in April."),
            _create("A trip in April."),
            ExtractedMemory(action="update", memory_id=str(uuid4()), content="Changed."),
            ExtractedMemory(action="delete", memory_id=str(uuid4())),
        ]
        async with _judging(native):
            pins = await module.judge_births(_OWNER, "run-1", actions, extraction_revision=0)

        assert native.await_count == 1
        assert pins.pin_of("A trip in April.", "personal") is False
        # What was never judged is born pinned.
        assert pins.pin_of("Changed.", "personal") is True

    async def test_nothing_is_asked_once_consent_is_withdrawn(self) -> None:
        native = AsyncMock(return_value=_answered(0.0))
        async with _judging(native, consent=None):
            pins = await module.judge_births(
                _OWNER, "run-1", [_create("A fact.")], extraction_revision=0
            )

        native.assert_not_awaited()
        assert pins.pin_of("A fact.", "personal") is True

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
                await module.judge_births(_OWNER, None, [_create("A fact.")], extraction_revision=0)
            assert current_tracker.get() is ambient
        finally:
            current_tracker.reset(token)

        assert seen[0] is None
        assert isinstance(seen[1], str) and seen[1].startswith("jev_memory_pin_")

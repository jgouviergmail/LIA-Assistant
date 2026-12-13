"""Which pending question a device's next message may answer: a clarification or a choice only."""

from __future__ import annotations

import pytest

from src.domains.agents.services.hitl.protocols import HitlInteractionType
from src.domains.agents.services.hitl.question_kinds import (
    ANSWERED_BY_NEXT_MESSAGE,
    CONFIRMATION_KINDS,
    answerable_by_next_message,
    assert_question_kinds_complete,
    interaction_type_of,
)

pytestmark = pytest.mark.unit


def _pending(kind: object) -> dict[str, object]:
    return {"action_requests": [{"type": kind}], "interrupt_ts": "t", "message_id": "m"}


def test_every_interaction_type_is_classed_once() -> None:
    assert_question_kinds_complete(member.value for member in HitlInteractionType)
    assert not ANSWERED_BY_NEXT_MESSAGE & CONFIRMATION_KINDS


@pytest.mark.parametrize("kind", sorted(ANSWERED_BY_NEXT_MESSAGE))
def test_a_clarification_and_a_choice_are_answered_by_the_next_message(kind: str) -> None:
    assert answerable_by_next_message(_pending(kind))


@pytest.mark.parametrize("kind", sorted(CONFIRMATION_KINDS))
def test_every_confirmation_waits_in_the_app(kind: str) -> None:
    assert not answerable_by_next_message(_pending(kind))


@pytest.mark.parametrize(
    "pending",
    [
        _pending("something_new"),
        _pending(""),
        _pending(None),
        {"action_requests": []},
        {"action_requests": "clarification"},
        {"type": "clarification"},
        {},
    ],
)
def test_a_kind_nobody_declared_waits_in_the_app(pending: dict[str, object]) -> None:
    assert not answerable_by_next_message(pending)


def test_the_kind_is_read_from_the_first_action_request() -> None:
    assert interaction_type_of(_pending("draft_critique")) == "draft_critique"
    assert interaction_type_of({"type": "clarification"}) == "unknown"


def test_a_type_left_out_or_classed_twice_stops_the_boot() -> None:
    with pytest.raises(RuntimeError, match="unclassed \\['brand_new'\\]"):
        assert_question_kinds_complete([*(m.value for m in HitlInteractionType), "brand_new"])
    with pytest.raises(RuntimeError, match="unknown \\['clarification'\\]"):
        assert_question_kinds_complete(
            m.value for m in HitlInteractionType if m is not HitlInteractionType.CLARIFICATION
        )

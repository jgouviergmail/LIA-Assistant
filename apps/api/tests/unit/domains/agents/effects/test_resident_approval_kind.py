"""A card a lived-in account's holder answers is filed as the holder's own confirmation.

Never as a person's (spec 2026-12-22, « Honesty »): the register names a kind of its own,
the strict draft families run under it as under any card's answer, and an approval that
was given without the card — the account's grants, the turn's own words, a Complete key —
keeps the kind that says so.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from src.domains.agents.api.resident_scope import resident_turn_ctx
from src.domains.agents.effects.digest import draft_digest
from src.domains.agents.effects.draft_approval import (
    DRAFT_APPROVAL_KINDS,
    DRAFT_CRITIQUE_KIND,
    EXTERNAL_KEY_AUTHORIZATION_KIND,
    MESSAGE_WAIVER_KIND,
    RESIDENT_CONFIRMATION_KIND,
    STANDING_AUTHORIZATION_KIND,
    valid_draft_approval,
)
from src.domains.agents.effects.scope import EffectScope
from src.domains.agents.services.draft_executor import _approval_of

pytestmark = pytest.mark.unit

CONTENT = {"operation_id": "reminder.delete", "values": {"reminder_id": "r-1"}}


def _in_a_residents_turn(decision: dict[str, Any]) -> dict[str, str]:
    token = resident_turn_ctx.set(uuid4())
    try:
        return _approval_of(decision, "d-1")
    finally:
        resident_turn_ctx.reset(token)


def test_a_card_the_resident_answers_is_filed_as_its_own_kind() -> None:
    assert _in_a_residents_turn({}) == {
        "approval_kind": RESIDENT_CONFIRMATION_KIND,
        "approval_ref": "d-1",
    }


def test_a_card_a_person_answers_keeps_its_kind() -> None:
    assert _approval_of({}, "d-1") == {
        "approval_kind": DRAFT_CRITIQUE_KIND,
        "approval_ref": "d-1",
    }


@pytest.mark.parametrize(
    "kind",
    [STANDING_AUTHORIZATION_KIND, MESSAGE_WAIVER_KIND, EXTERNAL_KEY_AUTHORIZATION_KIND],
)
def test_an_approval_given_without_the_card_keeps_its_kind(kind: str) -> None:
    assert _in_a_residents_turn({"approval_kind": kind})["approval_kind"] == kind


def test_a_kind_nobody_writes_is_not_taken_from_the_decision() -> None:
    # Only the kinds the dispatch node writes are read: the rest is the card's answer.
    forged = {"approval_kind": "routine_preapproval"}

    assert _in_a_residents_turn(forged)["approval_kind"] == RESIDENT_CONFIRMATION_KIND
    assert _approval_of(forged, "d-1")["approval_kind"] == DRAFT_CRITIQUE_KIND


def test_the_kind_is_its_own_word() -> None:
    assert RESIDENT_CONFIRMATION_KIND == "resident_confirmation"
    assert RESIDENT_CONFIRMATION_KIND != DRAFT_CRITIQUE_KIND
    assert RESIDENT_CONFIRMATION_KIND in DRAFT_APPROVAL_KINDS


def test_a_strict_draft_runs_under_the_residents_confirmation_of_that_very_draft() -> None:
    scope = EffectScope(
        run_id="run-1",
        idempotency_key="draft:d-1",
        source="user",
        approved=True,
        approval_kind=RESIDENT_CONFIRMATION_KIND,
        approval_ref="d-1",
        draft_digest=draft_digest(CONTENT),
    )

    assert valid_draft_approval(scope, CONTENT) is True
    # And of no other: the approval names the draft and the content it was given on.
    assert valid_draft_approval(scope, {**CONTENT, "values": {"reminder_id": "r-2"}}) is False

"""What approves a draft for a strict family: its card or the person's grants (ADR-418).

Either approval runs a strict draft (an application command, an SMS, a peer message)
only when it names the draft the executor's key names, on the content it executes.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.agents.effects.digest import draft_digest
from src.domains.agents.effects.draft_approval import (
    DRAFT_CRITIQUE_KIND,
    EXTERNAL_KEY_AUTHORIZATION_KIND,
    MESSAGE_WAIVER_KIND,
    STANDING_AUTHORIZATION_KIND,
    valid_draft_approval,
)
from src.domains.agents.effects.scope import EffectScope

pytestmark = pytest.mark.unit

CONTENT = {"operation_id": "reminder.create", "values": {"text": "Water the plants"}}


def _scope(**overrides: Any) -> EffectScope:
    """The scope the draft executor publishes for draft ``d-1``."""
    fields: dict[str, Any] = {
        "run_id": "run-1",
        "idempotency_key": "draft:d-1",
        "source": "scheduled",
        "approved": True,
        "approval_kind": DRAFT_CRITIQUE_KIND,
        "approval_ref": "d-1",
        "draft_digest": draft_digest(CONTENT),
    }
    fields.update(overrides)
    return EffectScope(**fields)


@pytest.mark.parametrize(
    "kind",
    [
        DRAFT_CRITIQUE_KIND,
        STANDING_AUTHORIZATION_KIND,
        MESSAGE_WAIVER_KIND,
        EXTERNAL_KEY_AUTHORIZATION_KIND,
    ],
)
def test_the_card_the_grants_or_the_words_approve_the_draft_they_name(kind: str) -> None:
    assert valid_draft_approval(_scope(approval_kind=kind), CONTENT) is True


@pytest.mark.parametrize(
    "overrides",
    [
        # The grants' approval naming its act, not the draft: no draft it binds to.
        {"approval_kind": STANDING_AUTHORIZATION_KIND, "approval_ref": "reminder"},
        # Approvals that are no draft's: an MCP call's, a routine's ticked server.
        {"approval_kind": "tool_confirmation"},
        {"approval_kind": "standing_choice"},
        {"approval_kind": "routine_preapproval"},
        {"approved": False},
        {"draft_digest": "another content"},
        {"idempotency_key": "draft:d-2"},
    ],
)
def test_anything_else_is_no_approval_of_this_draft(overrides: dict[str, Any]) -> None:
    assert valid_draft_approval(_scope(**overrides), CONTENT) is False


def test_no_scope_is_no_approval() -> None:
    assert valid_draft_approval(None, CONTENT) is False

"""The resident's vocabularies are closed, and what leaves in an export is decided."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import Column, String

from src.core.security.utils import encrypt_data
from src.domains.account_export.builder import _row_to_dict
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.users.account_deletion_service import build_purge_statements

pytestmark = pytest.mark.unit


def test_the_purge_takes_the_account_row_before_what_its_writers_add() -> None:
    # A session or a note is written while holding the account's row: removing that row
    # first is what makes the removal wait for a write in flight (and refuse the next).
    order = [name for name, _ in build_purge_statements(uuid4())]
    assert order.index("residents") < order.index("resident_sessions")
    assert order.index("residents") < order.index("resident_notes")


def test_every_session_end_is_a_bounded_word() -> None:
    assert {end.value for end in SessionEnd} == {
        "rested",
        "step_cap",
        "no_gesture",
        "quota_blocked",
        "refused",
        "truncated",
        "failed",
        "stopped",
        "abandoned",
    }


def test_every_wake_trigger_is_a_bounded_word() -> None:
    assert {trigger.value for trigger in WakeTrigger} == {
        "birth",
        "clock",
        "arrival",
        "mail",
        "manual",
    }


@pytest.mark.parametrize(
    ("column", "vocabulary"),
    [
        (Resident.__table__.c.last_ending, SessionEnd),
        (Resident.__table__.c.wake_trigger, WakeTrigger),
        (ResidentSession.__table__.c.ending, SessionEnd),
        (ResidentSession.__table__.c.trigger, WakeTrigger),
    ],
)
def test_every_word_fits_the_column_that_stores_it(
    column: Column[str], vocabulary: type[StrEnum]
) -> None:
    # A word longer than its column is an INSERT refused in production, never here.
    assert isinstance(column.type, String) and column.type.length is not None
    assert max(len(member.value) for member in vocabulary) <= column.type.length


def _row(**values: object) -> SimpleNamespace:
    """A row as the export builder reads one."""
    return SimpleNamespace(_mapping=values)


def test_the_notebook_leaves_an_export_readable() -> None:
    exported = _row_to_dict(
        "resident_notes",
        _row(user_id=uuid4(), position=0, text_encrypted=encrypt_data("what I am pursuing")),
        uuid4(),
    )
    assert exported["text_encrypted"] == "what I am pursuing"


def test_the_account_row_leaves_readable_and_without_its_claim() -> None:
    exported = _row_to_dict(
        "residents",
        _row(
            user_id=uuid4(),
            enabled=True,
            pause_note_encrypted=encrypt_data("until the review"),
            rest_line_encrypted=encrypt_data("look at the reminder"),
            claim_token=uuid4(),
            claimed_at=datetime.now(UTC),
            worker_boot_id=uuid4(),
            liveness_attested=True,
        ),
        uuid4(),
    )
    assert exported["pause_note_encrypted"] == "until the review"
    assert exported["rest_line_encrypted"] == "look at the reminder"
    # The claim of a session is the server's own fencing, never the account's data.
    assert not {"claim_token", "claimed_at", "worker_boot_id", "liveness_attested"} & set(exported)

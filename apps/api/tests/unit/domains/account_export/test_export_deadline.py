"""An archive reads no deadline for a record kept until its owner deletes it.

The stored instant of « kept » is an implementation detail of the lifetime
columns: it never reaches an export, and it never shortens the archive's life.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.retention import KEPT_UNTIL_DELETED
from src.domains.account_export.builder import export_deadline

pytestmark = pytest.mark.unit

SOON = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize("table", ["focus_intervals", "focus_attempts", "training_attempts"])
def test_a_kept_record_states_no_deadline_and_sets_none_on_its_archive(table: str) -> None:
    row: dict[str, object] = {"id": "x", "expires_at": KEPT_UNTIL_DELETED}

    assert export_deadline(table, row) is None
    assert row["expires_at"] is None


def test_a_record_with_a_deadline_still_bounds_its_archive() -> None:
    row: dict[str, object] = {"id": "x", "expires_at": SOON}

    assert export_deadline("training_payloads", row) == SOON
    assert row["expires_at"] == SOON


def test_another_table_is_left_alone_whatever_it_calls_expires_at() -> None:
    far = KEPT_UNTIL_DELETED + timedelta(days=1)
    row: dict[str, object] = {"expires_at": far}

    assert export_deadline("attachments", row) is None
    assert row["expires_at"] == far


def test_a_row_without_a_deadline_sets_none() -> None:
    assert export_deadline("focus_outcomes", {"id": "x"}) is None

"""Reading where the sweep of LIA's mailbox stands: a position is whole, or it is none."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from src.core.field_names import FIELD_LIA_MAILBOX_HISTORY_AT, FIELD_LIA_MAILBOX_HISTORY_ID
from src.domains.connectors.lia_mailbox_anchor import MailboxAnchor, anchor_of

READ_AT = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


def test_a_stored_position_is_read_with_its_instant() -> None:
    stored = {
        FIELD_LIA_MAILBOX_HISTORY_ID: "140",
        FIELD_LIA_MAILBOX_HISTORY_AT: READ_AT.isoformat(),
        "anything_else": True,
    }

    assert anchor_of(stored) == MailboxAnchor("140", READ_AT)


def test_an_instant_written_in_another_zone_is_the_same_instant() -> None:
    elsewhere = READ_AT.astimezone(timezone(timedelta(hours=5, minutes=30)))
    stored = {
        FIELD_LIA_MAILBOX_HISTORY_ID: "140",
        FIELD_LIA_MAILBOX_HISTORY_AT: elsewhere.isoformat(),
    }

    anchor = anchor_of(stored)

    assert anchor is not None and anchor.anchored_at == READ_AT
    assert anchor.anchored_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        {},
        {FIELD_LIA_MAILBOX_HISTORY_ID: "100"},
        {FIELD_LIA_MAILBOX_HISTORY_ID: "", FIELD_LIA_MAILBOX_HISTORY_AT: READ_AT.isoformat()},
        {FIELD_LIA_MAILBOX_HISTORY_ID: "100", FIELD_LIA_MAILBOX_HISTORY_AT: "yesterday"},
        # An instant with no zone names no instant.
        {FIELD_LIA_MAILBOX_HISTORY_ID: "100", FIELD_LIA_MAILBOX_HISTORY_AT: "2026-12-23T09:30:00"},
        {FIELD_LIA_MAILBOX_HISTORY_ID: 100, FIELD_LIA_MAILBOX_HISTORY_AT: READ_AT.isoformat()},
        {FIELD_LIA_MAILBOX_HISTORY_ID: "100", FIELD_LIA_MAILBOX_HISTORY_AT: 1766482200},
    ],
)
def test_a_position_that_cannot_be_read_is_no_position(metadata: dict[str, object] | None) -> None:
    assert anchor_of(metadata) is None

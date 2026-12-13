"""The panel's counts (``mail_analysis.panel.counted``): every visible row counted ONCE.

What is proven: a row with a category — the analysis', or the person's on a mail still being
analysed or whose analysis failed — counts in its category alone; a row with none counts as
being analysed, failed or answered before its analysis, by its status; so the parts always add
up to the total (ADR-185).

And the read's state is said as it stands NOW (``read_state``): measured 2026-11-25, a mailbox
connected again kept « this tool is not connected » on the panel for five minutes — the last
read's failure, recorded while the grant was revoked, until the next sweep read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.domains.connectors.act_refusals import (
    NOT_CONNECTED,
    PROVIDER_UNAVAILABLE,
    RECONNECT_REQUIRED,
)
from src.domains.mail_analysis.models import MailAnalysisItem, MailAnalysisPreferences
from src.domains.mail_analysis.panel import Shown, counted, read_state, row_out
from src.domains.mail_analysis.record import AnalysisRecord, RecordedLabel, seal_record
from src.domains.mail_analysis.schemas import MailAnalysisRowOut
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailCategory

pytestmark = pytest.mark.unit


def _shown(status: MailAnalysisStatus, category: MailCategory | None) -> Shown:
    row = MailAnalysisItem(status=status, received_at=datetime(2026, 11, 24, tzinfo=UTC))
    return Shown(row=row, category=category, priority=None)


@pytest.mark.parametrize(
    ("status", "category", "bucket"),
    [
        (MailAnalysisStatus.PENDING, None, "pending"),
        (MailAnalysisStatus.FAILED, None, "failed"),
        (MailAnalysisStatus.READY, None, "unjudged"),
        (MailAnalysisStatus.READY, MailCategory.URGENT, "urgent"),
        (MailAnalysisStatus.SORTED, MailCategory.ACTION, "action"),
        # The person gave a category to a mail still being analysed, or whose analysis failed.
        (MailAnalysisStatus.PENDING, MailCategory.NOISE, "noise"),
        (MailAnalysisStatus.FAILED, MailCategory.IMPORTANT, "important"),
    ],
    ids=[
        "being analysed",
        "failed",
        "answered before its analysis",
        "analysed",
        "being briefed",
        "categorised while being analysed",
        "categorised after a failure",
    ],
)
def test_each_row_counts_once_where_it_is_shown(
    status: MailAnalysisStatus, category: MailCategory | None, bucket: str
) -> None:
    counts = counted([_shown(status, category)])

    buckets = {
        **{key.value: value for key, value in counts.by_category.items()},
        "pending": counts.pending,
        "failed": counts.failed,
        "unjudged": counts.unjudged,
    }
    assert {key: value for key, value in buckets.items() if value} == {bucket: 1}
    assert counts.total == 1


def _preferences(
    code: str | None, failures: int, *, enabled: bool = True
) -> MailAnalysisPreferences:
    return MailAnalysisPreferences(
        enabled=enabled,
        synced_at=datetime(2026, 11, 25, 13, 35, tzinfo=UTC),
        sync_requested_at=datetime(2026, 11, 25, 16, 14, tzinfo=UTC),
        sync_failures=failures,
        sync_error_code=code,
        more_to_read=False,
    )


@pytest.mark.parametrize("stored", [NOT_CONNECTED, RECONNECT_REQUIRED])
def test_a_mailbox_connected_again_no_longer_says_it_is_not(stored: str) -> None:
    state = read_state(_preferences(stored, 10), "connected")

    # The connection was restored since that read: its failure says nothing of the present.
    assert (state.error_code, state.failures) == (None, 0)
    # When a read last succeeded and when one was asked stay what they are.
    assert state.synced_at == datetime(2026, 11, 25, 13, 35, tzinfo=UTC)
    assert state.requested_at == datetime(2026, 11, 25, 16, 14, tzinfo=UTC)


def test_a_failure_that_is_not_about_the_connection_is_still_said() -> None:
    state = read_state(_preferences(PROVIDER_UNAVAILABLE, 3), "connected")

    assert (state.error_code, state.failures) == (PROVIDER_UNAVAILABLE, 3)


@pytest.mark.parametrize(
    ("mailbox", "said"),
    [("none", NOT_CONNECTED), ("unavailable", RECONNECT_REQUIRED)],
)
@pytest.mark.parametrize("stored", [None, PROVIDER_UNAVAILABLE])
def test_a_mailbox_that_cannot_be_opened_now_is_said_before_any_read_fails(
    mailbox: str, said: str, stored: str | None
) -> None:
    # No read failed yet since the mailbox was disconnected: the panel would show nothing.
    state = read_state(_preferences(stored, 0 if stored is None else 2), mailbox)  # type: ignore[arg-type]

    assert state.error_code == said


@pytest.mark.parametrize("mailbox", ["none", "unavailable", "connected"])
def test_an_analysis_that_is_off_says_nothing_of_a_read(mailbox: str) -> None:
    off = read_state(_preferences(None, 0, enabled=False), mailbox)  # type: ignore[arg-type]
    never = read_state(None, mailbox)  # type: ignore[arg-type]

    assert (off.error_code, never.error_code, never.synced_at) == (None, None, None)


class TestTheLabelProposed:
    """The label a sort proposed reaches the row as the Tools' door takes it (2026-12-12)."""

    @staticmethod
    def _row(record: AnalysisRecord) -> MailAnalysisRowOut:
        row = MailAnalysisItem(
            id=uuid4(),
            message_id="m-1",
            status=MailAnalysisStatus.READY,
            received_at=datetime(2026, 11, 24, tzinfo=UTC),
        )
        return row_out(
            Shown(row=row, category=MailCategory.BILLING, priority=None),
            words=(None, seal_record(record)),
        )

    def test_a_proposed_label_is_offered_with_its_reference(self) -> None:
        out = self._row(
            AnalysisRecord(label=RecordedLabel(kind="folder", ref="Factures/2026", name="2026"))
        )

        assert out.label is not None
        assert out.label.model_dump() == {"kind": "folder", "ref": "Factures/2026", "name": "2026"}

    def test_a_row_with_none_offers_none(self) -> None:
        assert self._row(AnalysisRecord()).label is None

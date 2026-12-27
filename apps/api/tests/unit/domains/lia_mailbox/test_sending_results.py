"""Every way a send's row is closed says what the door answers (spec 2026-12-23, §8).

The door reads that answer while it closes the row of a send that a stop or a defect may be
ending: a reason with no answer would raise there, in place of the close, and leave the row
« claimed » for good. The table is held complete here, and a send that may have left is
never said refused — a caller with another way to write must not take it.
"""

from __future__ import annotations

import pytest

from src.domains.lia_mailbox import sending
from src.domains.lia_mailbox.models import SentStatus
from src.domains.lia_mailbox.sending import SendRefusal

pytestmark = pytest.mark.unit


def _reasons() -> set[str]:
    """Every code the module closes a send's row with."""
    return {value for name, value in vars(sending).items() if name.startswith("_REASON_")}


def test_every_reason_a_send_is_closed_with_has_its_answer() -> None:
    assert _reasons() == set(sending._REFUSAL_OF)
    assert len(_reasons()) >= 4


@pytest.mark.parametrize("reason", sorted(_reasons()))
def test_a_send_that_did_not_leave_is_read_from_its_reason(reason: str) -> None:
    closed = sending._Delivery(SentStatus.FAILED, reason)

    assert sending._refusal_of(closed) is sending._REFUSAL_OF[reason]


def test_a_send_that_may_have_left_is_never_said_refused() -> None:
    for reason in (sending._REASON_ANSWER_LOST, sending._REASON_INTERRUPTED):
        assert sending._REFUSAL_OF[reason] is SendRefusal.UNKNOWN


def test_a_send_that_left_is_no_refusal() -> None:
    assert sending._refusal_of(sending._Delivery(SentStatus.SENT)) is None

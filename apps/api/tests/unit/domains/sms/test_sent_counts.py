"""The sent-SMS count reads every state of the hand-off vocabulary, once (ADR-394, ADR-185)."""

from __future__ import annotations

from typing import get_args

import pytest

from src.domains.sms import sent_counts
from src.domains.sms.sending_schemas import OutgoingState

pytestmark = pytest.mark.unit


def test_every_hand_off_state_is_counted_exactly_once() -> None:
    """A state the vocabulary gains must be placed, or the statistics drop it in silence."""
    settled = set(sent_counts._SETTLED)
    on_its_way = set(sent_counts._ON_ITS_WAY)

    assert settled | on_its_way == set(get_args(OutgoingState))
    assert not settled & on_its_way


def test_the_total_is_every_outcome_the_page_shows() -> None:
    """The figure beside « SMS sent from LIA » is the sum of the four outcomes, never more."""
    outcomes = sent_counts.SentOutcomes(emailed=2, failed=1, unknown=1, in_progress=3)

    assert outcomes.total == 7
    assert sent_counts.SentOutcomes().total == 0

"""What a send asks, and how a hand-off reads (spec 2026-11-18, § 5.4).

The vocabulary is one ``Literal`` the CHECK constraints hold too (ADR-303); a hand-off nobody
settled is told as it stands — never taken over, never « sent ».
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import get_args
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import CheckConstraint

from src.core.config import settings
from src.core.constants import SMS_SEND_HAND_OFF_BOUND_SECONDS
from src.domains.sms.sending_models import SmsOutgoing
from src.domains.sms.sending_schemas import (
    OutgoingState,
    SmsAuthor,
    SmsSendRequest,
    displayed_state,
    read_author,
    read_state,
)

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
_BOUND = timedelta(seconds=SMS_SEND_HAND_OFF_BOUND_SECONDS)


def _checked(name: str) -> set[str]:
    constraint = next(
        item
        for item in SmsOutgoing.__table__.constraints
        if isinstance(item, CheckConstraint) and item.name == name
    )
    return set(re.findall(r"'(\w+)'", str(constraint.sqltext)))


class TestTheVocabulary:
    def test_the_states_are_the_ones_the_table_holds(self) -> None:
        assert set(get_args(OutgoingState)) == _checked("ck_sms_outgoing_state")
        assert {read_state(state) for state in get_args(OutgoingState)} == set(
            get_args(OutgoingState)
        )

    def test_the_authors_are_the_ones_the_table_holds(self) -> None:
        assert set(get_args(SmsAuthor)) == _checked("ck_sms_outgoing_author")
        assert {read_author(author) for author in get_args(SmsAuthor)} == set(get_args(SmsAuthor))

    @pytest.mark.parametrize("stored", ["sent", "delivered", ""])
    def test_a_spelling_nobody_wrote_is_a_defect(self, stored: str) -> None:
        with pytest.raises(ValueError):
            read_state(stored)
        with pytest.raises(ValueError):
            read_author(stored)


class TestHowAHandOffReads:
    @pytest.mark.parametrize("state", ["emailed", "failed", "unknown"])
    def test_a_settled_hand_off_reads_as_it_was_settled_forever(self, state: OutgoingState) -> None:
        assert displayed_state(state, _NOW - timedelta(days=30), _NOW) == state

    def test_an_attempt_nobody_settled_may_have_left(self) -> None:
        assert displayed_state("sending", _NOW - _BOUND, _NOW) == "sending"
        assert displayed_state("sending", _NOW - _BOUND - timedelta(seconds=1), _NOW) == "unknown"

    def test_a_claim_waits_for_every_recipient_ahead_of_it_then_reads_not_handed_over(
        self,
    ) -> None:
        patience = _BOUND * settings.sms_send_max_recipients
        assert displayed_state("queued", _NOW - patience, _NOW) == "queued"
        assert displayed_state("queued", _NOW - patience - timedelta(seconds=1), _NOW) == "failed"


class TestTheRequest:
    def test_the_text_is_kept_with_its_line_breaks_normalised(self) -> None:
        request = SmsSendRequest(
            recipients=("+33612345678",), body="Ligne 1\r\nLigne 2\n", idempotency_key=uuid4()
        )
        assert request.body == "Ligne 1\nLigne 2"

    @pytest.mark.parametrize(
        "fields",
        [
            {"recipients": ()},
            {"recipients": ("+33612345678", " +33612345678 ")},
            {"recipients": ("x" * 65,)},
            {"recipients": ("+33612345678", "+33698765432"), "in_reply_to": uuid4()},
            {"body": ""},
            {"body": "Bip\x07"},
            {"body": "a" * (settings.sms_send_max_body_chars + 1)},
            {
                "recipients": tuple(
                    f"+3361234{index:04d}" for index in range(settings.sms_send_max_recipients + 1)
                )
            },
        ],
        ids=[
            "no-recipient",
            "same-recipient-twice",
            "recipient-too-long",
            "answer-to-two",
            "empty-text",
            "control-character",
            "text-too-long",
            "too-many-recipients",
        ],
    )
    def test_a_malformed_request_is_refused(self, fields: dict[str, object]) -> None:
        base: dict[str, object] = {
            "recipients": ("+33612345678",),
            "body": "Coucou",
            "idempotency_key": uuid4(),
        }
        with pytest.raises(ValidationError):
            SmsSendRequest.model_validate({**base, **fields})

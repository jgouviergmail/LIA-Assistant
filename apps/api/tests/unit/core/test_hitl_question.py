"""A pending question, read the way the HITL interactions write it: its kind and the drafts it asks.

A device that asked for concise answers is told which acts wait for a confirmation (external
access): every draft the question asks to confirm now — a lot confirmed whole, the sequence its
first card opens, or the one draft — and none for a question that names no draft.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.hitl_question import (
    AskedDraft,
    confirmable_until,
    drafts_asked,
    first_action_request,
    interaction_type_of,
)

pytestmark = pytest.mark.unit

EMAIL = {"to": "paul@example.org", "subject": "Réunion"}
SMS = {"recipients": [{"name": "Marie"}], "body": "J'arrive"}


def _request(**fields: Any) -> dict[str, Any]:
    return {"type": "draft_critique", "draft_type": "email", "draft_content": EMAIL, **fields}


class TestTheFirstRequest:
    def test_it_is_read_from_a_record_or_a_chunk(self) -> None:
        assert first_action_request({"action_requests": [_request(), {"type": "x"}]}) == _request()

    @pytest.mark.parametrize(
        "record",
        [{}, {"action_requests": []}, {"action_requests": "x"}, {"action_requests": ["x"]}],
    )
    def test_a_record_that_names_none_reads_empty(self, record: dict[str, Any]) -> None:
        assert first_action_request(record) == {}

    def test_the_kind_is_read_from_it(self) -> None:
        assert interaction_type_of({"action_requests": [_request()]}) == "draft_critique"
        assert interaction_type_of({}) == "unknown"


class TestTheDraftsAQuestionAsks:
    def test_a_draft_alone_is_asked_alone(self) -> None:
        assert drafts_asked(_request()) == (AskedDraft("email", EMAIL),)

    def test_a_lot_confirmed_whole_asks_every_draft_of_it(self) -> None:
        lot = [
            {"draft_id": "a", "draft_type": "email", "draft_content": EMAIL},
            # An entry that does not repeat its type is of the lot's.
            {"draft_id": "b", "draft_content": {"to": "jo@example.org"}},
        ]

        asked = drafts_asked(_request(batch_total=2, batch_drafts=lot))

        assert asked == (
            AskedDraft("email", EMAIL),
            AskedDraft("email", {"to": "jo@example.org"}),
        )

    def test_the_first_card_of_a_sequence_asks_every_draft_of_it(self) -> None:
        sequence = [
            {"draft_type": "email", "draft_content": EMAIL},
            {"draft_type": "sms", "draft_content": SMS},
        ]

        asked = drafts_asked(_request(sequence_index=1, sequence_total=2, sequence_drafts=sequence))

        assert asked == (AskedDraft("email", EMAIL), AskedDraft("sms", SMS))

    def test_a_later_card_of_a_sequence_asks_its_own_draft(self) -> None:
        later = _request(draft_type="sms", draft_content=SMS, sequence_index=2, sequence_total=2)

        assert drafts_asked(later) == (AskedDraft("sms", SMS),)

    def test_a_draft_whose_content_is_unreadable_keeps_its_type(self) -> None:
        assert drafts_asked(_request(draft_content="?")) == (AskedDraft("email", {}),)

    @pytest.mark.parametrize(
        "request_",
        [
            {"type": "clarification", "question": "Quel Paul ?"},
            {},
            {"type": "draft_critique", "draft_type": ""},
            {"type": "draft_critique", "draft_type": 3},
        ],
    )
    def test_a_question_that_names_no_draft_asks_none(self, request_: dict[str, Any]) -> None:
        assert drafts_asked(request_) == ()

    def test_an_entry_of_a_lot_that_is_no_draft_is_not_one(self) -> None:
        lot = [{"draft_type": "email", "draft_content": EMAIL}, "x", {"draft_type": 3}]

        asked = drafts_asked(_request(batch_total=3, batch_drafts=lot, draft_type=""))

        assert asked == (AskedDraft("email", EMAIL),)


class TestUntilWhenWhatIsAskedCanBeConfirmed:
    """An application act states until when it can be confirmed; no other draft does."""

    @staticmethod
    def _act(expires_at: object) -> AskedDraft:
        return AskedDraft("application_action", {"expires_at": expires_at})

    def test_the_act_that_ends_first_ends_the_question(self) -> None:
        # Compared as instants: the later clock time is the earlier moment.
        asked = (
            self._act("2026-12-25T02:16:00+00:00"),
            AskedDraft("email", EMAIL),
            self._act("2026-12-25T03:10:00+01:00"),
        )

        assert confirmable_until(asked) == datetime(2026, 12, 25, 2, 10, tzinfo=UTC)

    def test_a_question_that_asks_no_act_states_none(self) -> None:
        assert confirmable_until(()) is None
        assert confirmable_until((AskedDraft("email", EMAIL),)) is None

    @pytest.mark.parametrize(
        "unreadable", [None, "", "demain", 1_766_628_960, "2026-12-25T02:16:00"]
    )
    def test_a_validity_that_reads_as_no_instant_is_none(self, unreadable: object) -> None:
        assert confirmable_until((self._act(unreadable),)) is None

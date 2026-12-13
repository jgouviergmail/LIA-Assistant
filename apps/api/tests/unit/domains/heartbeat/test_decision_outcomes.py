"""Every heartbeat decision says what became of it, on a bounded vocabulary.

94 decisions of 100 on the development instance ended in silence, and of each
only the LENGTH of its reason was kept (measured 2026-12-08): nothing could tell
less noise from lost information when the prompt or the slot's model changed,
and the share of decisions that notified moved from 25 % to 6 % in two months
with no way to say why. The model now names the ground of a skip from a closed
list, and the code names the skips it decides itself.
"""

from __future__ import annotations

from typing import get_args

import pytest

from src.core.prompt_store import read_prompt_file
from src.domains.heartbeat.schemas import (
    HeartbeatDecision,
    HeartbeatOutcome,
    HeartbeatSkipReason,
)

pytestmark = pytest.mark.unit

_DECLARED = [reason for reason in get_args(HeartbeatSkipReason) if reason != "none"]


def _skip(**fields: object) -> HeartbeatDecision:
    return HeartbeatDecision.model_validate({"action": "skip", "reason": "r", **fields})


class TestWhatTheModelMayDeclare:
    def test_the_schema_publishes_the_closed_list(self) -> None:
        published = HeartbeatDecision.model_json_schema()["properties"]["skip_reason"]

        assert published["enum"] == [
            "none",
            "nothing_notable",
            "low_value",
            "already_covered",
            "bad_timing",
        ]

    def test_a_decision_that_names_no_reason_reads_none(self) -> None:
        assert _skip().skip_reason == "none"

    @pytest.mark.parametrize("written", [None, "because", 3, ["bad_timing"], ""])
    def test_a_reason_outside_the_list_never_costs_the_decision(self, written: object) -> None:
        """The reason annotates a decision already paid for: repaired, never refused."""
        assert _skip(skip_reason=written).skip_reason == "none"

    @pytest.mark.parametrize("respelled", ["Bad-Timing", "BAD TIMING", " bad_timing "])
    def test_a_respelled_reason_is_read_as_written(self, respelled: str) -> None:
        assert _skip(skip_reason=respelled).skip_reason == "bad_timing"

    def test_the_prompt_names_every_value_the_schema_accepts(self) -> None:
        """What the code reads back is what the prompt publishes (ADR-284)."""
        prompt = read_prompt_file("heartbeat_decision_prompt")

        for value in get_args(HeartbeatSkipReason):
            assert f'"{value}"' in prompt


class TestWhatBecameOfADecision:
    def test_a_notification_is_a_notify(self) -> None:
        decision = HeartbeatDecision(
            action="notify", reason="r", message_draft="m", priority="medium"
        )

        assert decision.outcome is HeartbeatOutcome.NOTIFY

    @pytest.mark.parametrize("reason", _DECLARED)
    def test_a_silence_reads_as_the_ground_the_model_named(self, reason: str) -> None:
        assert _skip(skip_reason=reason).outcome.value == reason

    def test_a_silence_that_names_no_ground_is_unspecified(self) -> None:
        assert _skip().outcome is HeartbeatOutcome.UNSPECIFIED

    def test_a_notification_is_never_read_as_the_ground_it_also_wrote(self) -> None:
        """The action decides; a stray reason on a notification says nothing."""
        decision = HeartbeatDecision.model_validate(
            {
                "action": "notify",
                "reason": "r",
                "message_draft": "m",
                "priority": "high",
                "skip_reason": "bad_timing",
            }
        )

        assert decision.outcome is HeartbeatOutcome.NOTIFY

    def test_a_skip_the_code_decided_says_which(self) -> None:
        """Never the model's own silence: the counter must tell the two apart."""
        withheld = HeartbeatDecision.withheld("gone", HeartbeatOutcome.SOURCE_WITHDRAWN)

        assert withheld.action == "skip"
        assert withheld.outcome is HeartbeatOutcome.SOURCE_WITHDRAWN

    def test_every_ground_the_model_may_name_is_an_outcome(self) -> None:
        """One vocabulary: a ground the counter could not label would raise at the read."""
        assert set(_DECLARED) <= {outcome.value for outcome in HeartbeatOutcome}

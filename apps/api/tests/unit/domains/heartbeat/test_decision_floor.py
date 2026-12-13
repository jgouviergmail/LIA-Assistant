"""A notification its own author rates « low » is not sent.

The decision prompt says it twice — a signal that only qualifies as « low » does
not notify, and a notification is « medium » or « high » — and nothing held the
model to it: 1 notification of the last 100 on the development instance went
out rated « low » (measured 2026-12-08). The decision door now applies the rule
the prompt publishes (ADR-284).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.domains.heartbeat.schemas import (
    HeartbeatContext,
    HeartbeatDecision,
    HeartbeatOutcome,
    withhold_low_priority,
)

pytestmark = pytest.mark.unit


def _notify(priority: str) -> HeartbeatDecision:
    return HeartbeatDecision.model_validate(
        {
            "action": "notify",
            "reason": "a signal",
            "message_draft": "A draft.",
            "priority": priority,
            "sources_used": ["UNREAD_EMAILS"],
        }
    )


class TestTheFloor:
    def test_a_notification_rated_low_becomes_a_skip(self) -> None:
        withheld = withhold_low_priority(_notify("low"))

        assert withheld.action == "skip"
        assert withheld.message_draft is None
        # Counted apart from a silence the model chose: it measures how often a
        # model breaks the rule the prompt gives it.
        assert withheld.outcome is HeartbeatOutcome.LOW_PRIORITY_WITHHELD

    @pytest.mark.parametrize("priority", ["medium", "high"])
    def test_a_notification_worth_sending_is_left_as_decided(self, priority: str) -> None:
        decision = _notify(priority)

        assert withhold_low_priority(decision) is decision

    def test_a_skip_is_left_as_decided(self) -> None:
        decision = HeartbeatDecision(action="skip", reason="nothing")

        assert withhold_low_priority(decision) is decision


class TestTheDecisionDoorAppliesIt:
    async def test_a_low_notification_is_withheld_and_its_tokens_are_kept(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What the model spent is owed whatever becomes of its answer (ADR-272)."""
        from src.domains.heartbeat import prompts
        from src.infrastructure.llm.token_capture import TokenCaptureHandler

        capture = TokenCaptureHandler("decision-model")

        async def decide(**kwargs: object) -> HeartbeatDecision:
            capture.tokens_in = 41
            capture.tokens_out = 9
            return _notify("low")

        monkeypatch.setattr(prompts, "TokenCaptureHandler", lambda name: capture)
        monkeypatch.setattr(prompts, "sms_signal_current", AsyncMock(return_value=True))
        monkeypatch.setattr(
            "src.infrastructure.llm.get_llm",
            lambda slot: SimpleNamespace(model_name="decision-model"),
        )
        monkeypatch.setattr(
            "src.core.llm_config_helper.get_llm_config_for_agent",
            lambda *args: SimpleNamespace(
                provider="openai", model="decision-model", context_window=128000
            ),
        )
        monkeypatch.setattr(
            "src.infrastructure.llm.structured_output.get_structured_output", decide
        )

        decision, spent_in, spent_out, *_ = await prompts.get_heartbeat_decision(
            HeartbeatContext(), "en"
        )

        assert decision.action == "skip"
        assert (spent_in, spent_out) == (41, 9)

"""Tests for the extended HeartbeatDecision schema (ADR-135)."""

from collections.abc import Sequence

import pytest
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from pydantic import ValidationError

from src.domains.heartbeat.schemas import HeartbeatDecision
from src.infrastructure.llm.structured_output import _structured_via_auto_tool


class _AnswersWithAToolCall(FakeMessagesListChatModel):
    """A chat model answering its scripted messages, whatever tools it is bound to."""

    def bind_tools(
        self,
        tools: Sequence[object],
        *,
        tool_choice: str | None = None,
        **kwargs: object,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self


@pytest.mark.unit
class TestExtendedDecision:
    def test_valid_enum_labels_accepted(self) -> None:
        decision = HeartbeatDecision(
            action="notify",
            reason="r",
            message_draft="m",
            sources_used=["USER_INTERESTS", "CURRENT_WEATHER"],
            interest_topic="Cinéma A24",
        )
        assert decision.interest_topic == "Cinéma A24"

    def test_a_respelled_label_is_repaired(self) -> None:
        decision = HeartbeatDecision(
            action="skip",
            reason="r",
            sources_used=["USER MEMORIES", "workboard", "upcoming-calendar-events"],
        )
        assert decision.sources_used == ["USER_MEMORIES", "WORKBOARD", "UPCOMING_CALENDAR_EVENTS"]

    def test_a_label_naming_no_source_is_dropped_never_fatal(self) -> None:
        """Production 2026-10-17: one such label cost the WHOLE decision, three ticks of five."""
        decision = HeartbeatDecision(
            action="notify",
            reason="r",
            message_draft="m",
            sources_used=["UNREAD_EMAILS", "USER_RHYTHM", "RECENT_HEARTBEAT_NOTIFICATIONS", 3],
        )
        assert decision.sources_used == ["UNREAD_EMAILS"]

    def test_a_single_label_and_null_are_read_as_lists(self) -> None:
        single = HeartbeatDecision(action="skip", reason="r", sources_used="WORKBOARD")
        null = HeartbeatDecision(action="skip", reason="r", sources_used=None)

        assert single.sources_used == ["WORKBOARD"]
        assert null.sources_used == []

    def test_a_wrong_type_stays_an_error(self) -> None:
        with pytest.raises(ValidationError):
            HeartbeatDecision(action="skip", reason="r", sources_used={"a": 1})

    def test_the_published_schema_still_names_the_vocabulary(self) -> None:
        """The enum is what steers the model: tolerance must not cost it."""
        items = HeartbeatDecision.model_json_schema()["properties"]["sources_used"]["items"]

        assert "UNREAD_EMAILS" in items["enum"]
        assert "USER_RHYTHM" not in items["enum"]
        # ADR-375: HABITS labelled the retired missed-routine section; no
        # section carries it, so the model is no longer offered it.
        assert "HABITS" not in items["enum"]

    async def test_the_auto_tool_door_keeps_the_decision(self) -> None:
        """The incident, replayed on the door a model that refuses a forced tool takes."""
        raw = AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "HeartbeatDecision",
                    "args": {
                        "action": "skip",
                        "reason": "Quiet hours.",
                        "sources_used": ["UPCOMING_CALENDAR_EVENTS", "OPEN_LOOPS", "USER_RHYTHM"],
                    },
                    "id": "call_1",
                    "type": "tool_call",
                }
            ],
        )

        decision = await _structured_via_auto_tool(
            llm=_AnswersWithAToolCall(responses=[raw]),
            messages=[],
            schema=HeartbeatDecision,
            reasoning_emit=None,
            provider="anthropic",
        )

        assert decision is not None
        assert decision.sources_used == ["UPCOMING_CALENDAR_EVENTS", "OPEN_LOOPS"]

    def test_interest_topic_defaults_none(self) -> None:
        decision = HeartbeatDecision(action="skip", reason="r")
        assert decision.interest_topic is None


@pytest.mark.unit
class TestAPriorityLeftOut:
    """A notification's priority the model did not write is not a judgement of « low »."""

    @pytest.mark.parametrize("unwritten", [{}, {"priority": None}], ids=["left out", "null"])
    def test_a_notification_without_a_priority_is_not_read_as_low(
        self, unwritten: dict[str, None]
    ) -> None:
        """A declared function may leave a defaulted field out; « low » would then cost the send."""
        decision = HeartbeatDecision.model_validate(
            {"action": "notify", "reason": "r", "message_draft": "m", **unwritten}
        )

        assert decision.priority == "medium"

    def test_a_skip_without_a_priority_keeps_the_schema_default(self) -> None:
        """A null is repaired on a skip too, where the priority says nothing."""
        decision = HeartbeatDecision.model_validate(
            {"action": "skip", "reason": "r", "priority": None}
        )

        assert decision.priority == "low"

    def test_what_the_model_rated_low_stays_what_it_said(self) -> None:
        """Repaired never means upgraded: the decision door reads the rating as written."""
        decision = HeartbeatDecision(action="notify", reason="r", message_draft="m", priority="low")

        assert decision.priority == "low"

    def test_the_published_schema_is_unchanged(self) -> None:
        priority = HeartbeatDecision.model_json_schema()["properties"]["priority"]

        assert priority["enum"] == ["low", "medium", "high"]


@pytest.mark.unit
class TestLegacyRowsStillSerialize:
    """The canonical Literal is confined to the LLM structured output.

    Production rows predating ADR-135 carry free-text labels ("USER MEMORIES");
    the history API must keep serializing them, so the response schema stays
    `list[str]`. This test pins that blast radius.
    """

    def test_history_response_accepts_legacy_labels(self) -> None:
        from datetime import UTC, datetime
        from uuid import uuid4

        from src.domains.heartbeat.schemas import HeartbeatNotificationResponse

        response = HeartbeatNotificationResponse(
            id=uuid4(),
            created_at=datetime.now(UTC),
            content="legacy notification",
            sources_used=["USER MEMORIES", "calendar"],  # both legacy spellings
            priority="low",
            user_feedback=None,
        )

        assert response.sources_used == ["USER MEMORIES", "calendar"]

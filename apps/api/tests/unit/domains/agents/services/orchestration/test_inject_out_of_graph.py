"""Voice-only exchanges enter the next turn in order, both roles (ADR-299, spec A7);
proactive notifications keep entering as before."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from src.core.constants import LIVE_TURN_MESSAGE_TYPE
from src.domains.agents.services.orchestration.service import OrchestrationService
from src.infrastructure.llm.message_view import (
    MODEL_VIEW_KEY,
    MODEL_VIEW_VERSION,
    content_for_model,
)

pytestmark = pytest.mark.unit


def _row(role: str, content: str, type_: str) -> SimpleNamespace:
    return SimpleNamespace(
        role=role, content=content, message_metadata={"type": type_}, created_at=datetime.now(UTC)
    )


async def _inject(rows: list[SimpleNamespace]) -> list:
    repo = MagicMock()
    repo.get_proactive_messages_after = AsyncMock(return_value=rows)
    state: dict = {"messages": []}
    with (
        patch("src.domains.conversations.repository.ConversationRepository", return_value=repo),
        patch("src.infrastructure.database.get_db_context") as ctx,
    ):
        ctx.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
        ctx.return_value.__aexit__ = AsyncMock(return_value=False)
        service = OrchestrationService.__new__(OrchestrationService)
        count = await service._inject_proactive_messages(state, uuid.uuid4(), None, "run")
    assert count == len(rows)
    return state["messages"]


async def test_injects_a_human_then_an_ai_message_in_order() -> None:
    messages = await _inject(
        [
            _row("user", "hello", LIVE_TURN_MESSAGE_TYPE),
            _row("assistant", "hi!", LIVE_TURN_MESSAGE_TYPE),
            _row("assistant", "a reminder", "proactive_reminder"),
        ]
    )
    assert isinstance(messages[0], HumanMessage) and messages[0].content == "hello"
    assert isinstance(messages[1], AIMessage) and messages[1].content == "hi!"
    assert messages[0].additional_kwargs["live_turn"] is True
    assert messages[1].additional_kwargs["live_turn"] is True
    assert messages[2].additional_kwargs["proactive_notification"] is True
    assert messages[2].additional_kwargs["proactive_type"] == "proactive_reminder"


async def test_a_proactive_row_keeps_its_shape() -> None:
    messages = await _inject([_row("assistant", "news", "proactive_interest")])
    assert isinstance(messages[0], AIMessage)
    assert "live_turn" not in messages[0].additional_kwargs


async def test_a_discussion_is_a_stable_assistant_opening_and_keeps_reply_extraction_context():
    from src.domains.agents.services.memory_extraction_context import format_messages_for_extraction

    row = _row(
        "assistant",
        "Would you like to talk about the fictional appointment?",
        "proactive_discussion",
    )
    row.id = uuid.uuid4()
    row.message_metadata["discussion_id"] = str(uuid.uuid4())
    messages = await _inject([row])
    opening = messages[0]
    assert isinstance(opening, AIMessage) and opening.id == str(row.id)
    assert opening.additional_kwargs.get("proactive_discussion") is True
    assert not opening.additional_kwargs.get("proactive_notification")
    formatted = format_messages_for_extraction(
        [opening, HumanMessage(content="Do not bring it up again.")], zone=UTC
    )
    assert "fictional appointment" in formatted and "Do not bring it up again" in formatted


async def test_a_row_archived_with_a_model_view_is_read_by_the_model_through_it() -> None:
    """An operations run's late answer (ADR-408): the person read it whole, the model its account."""
    row = _row("assistant", "The whole report, as the person read it.", "proactive_devops_run")
    row.message_metadata[MODEL_VIEW_KEY] = {
        "version": MODEL_VIEW_VERSION,
        "content": "Operations run ended: succeeded. A bounded account.",
    }

    (message,) = await _inject([row])

    assert message.content == "The whole report, as the person read it."
    assert content_for_model(message) == "Operations run ended: succeeded. A bounded account."
    assert message.additional_kwargs["proactive_notification"] is True


async def test_a_row_with_no_model_view_is_read_as_it_was_written() -> None:
    (message,) = await _inject([_row("assistant", "a reminder", "proactive_reminder")])

    assert MODEL_VIEW_KEY not in message.additional_kwargs
    assert content_for_model(message) == "a reminder"


async def test_a_view_that_is_no_view_is_not_carried() -> None:
    row = _row("assistant", "a reminder", "proactive_reminder")
    row.message_metadata[MODEL_VIEW_KEY] = "not a view"

    (message,) = await _inject([row])

    assert MODEL_VIEW_KEY not in message.additional_kwargs

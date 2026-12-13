"""A reply keeps the person's words their own: the reference rides beside them.

The archived row's content is what the person typed; its metadata names the
message it answers (id, instant, display excerpt). A reference the server
refuses is said in the person's language, never as a generic failure.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.conversation_target import ConversationKind
from src.core.reply_context import ReplyContext, ReplyUnavailable
from src.domains.agents.api import turn_preparation
from src.domains.agents.api.archive_first import archive_user_message_first
from src.domains.agents.api.archive_metadata import with_reply_stamp
from src.domains.agents.api.error_messages import SSEErrorMessages
from src.domains.agents.api.turn_preparation import TurnStateRequest, prepare_turn_state
from tests.fixtures.conversation_cases import conversation_target

pytestmark = pytest.mark.unit

REPLY = ReplyContext(
    message_id=uuid.UUID("00000000-0000-4000-8000-0000000000a1"),
    written_at=datetime(2026, 12, 11, 8, 2, tzinfo=UTC),
    written_label="Fri 11 Dec 2026, 09:02",
    quote="Bonjour Jérôme. Tu as prévu de lui souhaiter une bonne journée ?",
    cut=False,
    excerpt="Bonjour Jérôme. Tu as prévu de lui souhaiter une bonne journée ?",
)
STAMP = {
    "version": 1,
    "message_id": "00000000-0000-4000-8000-0000000000a1",
    "written_at": "2026-12-11T08:02:00+00:00",
    "excerpt": "Bonjour Jérôme. Tu as prévu de lui souhaiter une bonne journée ?",
}


def test_reply_stamp_is_a_new_dict() -> None:
    metadata = {"run_id": "run-1"}
    stamped = with_reply_stamp(metadata, REPLY)
    assert stamped == {"run_id": "run-1", "reply_to": STAMP}
    assert metadata == {"run_id": "run-1"}


def test_no_reply_returns_the_same_object() -> None:
    metadata = {"run_id": "run-1"}
    assert with_reply_stamp(metadata, None) is metadata


def _db_context() -> MagicMock:
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=MagicMock())
    context.__aexit__ = AsyncMock(return_value=False)
    return context


async def test_archived_words_stay_the_persons() -> None:
    conv_service = MagicMock()
    conv_service.archive_message = AsyncMock(return_value=MagicMock(id=uuid.uuid4()))
    with patch("src.infrastructure.database.get_db_context", return_value=_db_context()):
        await archive_user_message_first(
            conv_service=conv_service,
            conversation_id=uuid.uuid4(),
            user_message="oui, ce soir",
            run_id="run-1",
            is_hitl_resumption=False,
            attachment_meta={},
            stt_kwargs={},
            reply=REPLY,
        )
    args = conv_service.archive_message.await_args.args
    assert args[2] == "oui, ce soir"
    assert args[3]["reply_to"] == STAMP


class _Orchestration:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    async def load_or_create_state(self, **kwargs: Any) -> dict[str, Any]:
        self.kwargs = kwargs
        return {"messages": [], "metadata": {}}


class _Conversations:
    def __init__(self) -> None:
        self.archived: list[tuple[str, dict[str, Any]]] = []

    async def archive_message(
        self, conversation_id: uuid.UUID, role: str, content: str, metadata: dict, db: Any, **_: Any
    ) -> SimpleNamespace:
        self.archived.append((content, metadata))
        return SimpleNamespace(id=uuid.uuid4())


async def test_prepare_turn_state_hands_the_reply_to_state_and_archive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @asynccontextmanager
    async def fake_db_context() -> AsyncIterator[object]:
        yield object()

    async def nothing_stands_last(conversation_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        return False

    monkeypatch.setattr("src.infrastructure.database.get_db_context", fake_db_context)
    monkeypatch.setattr(turn_preparation, "note_request_message", lambda _row: None)
    monkeypatch.setattr(turn_preparation, "note_reply", nothing_stands_last)
    user_id = uuid.uuid4()
    request = TurnStateRequest(
        target=conversation_target(user_id, uuid.uuid4(), kind=ConversationKind.MAIN),
        user_message="oui, ce soir",
        user_id=user_id,
        session_id="sess",
        run_id="run-1",
        user_timezone="Europe/Paris",
        user_language="fr",
        oauth_scopes=[],
        personality_instruction=None,
        is_hitl_resumption=False,
        user_display_name=None,
        hitl_decision=None,
        attachment_ids=None,
        auto_approve_plan=False,
        archive_user_message=True,
        reply=REPLY,
    )
    orchestration = _Orchestration()
    conversations = _Conversations()
    await prepare_turn_state(
        request,
        graph=object(),
        orchestration_service=orchestration,  # type: ignore[arg-type]
        conv_service=conversations,  # type: ignore[arg-type]
    )
    assert orchestration.kwargs["reply"] is REPLY
    ((content, metadata),) = conversations.archived
    assert content == "oui, ce soir"
    assert metadata["reply_to"] == STAMP


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_reply_unavailable_is_said_in_six_languages(language: str) -> None:
    said = SSEErrorMessages.stream_error(ReplyUnavailable(), language)  # type: ignore[arg-type]
    generic = SSEErrorMessages.stream_error(ValueError("boom"), language)  # type: ignore[arg-type]
    assert said and said != generic

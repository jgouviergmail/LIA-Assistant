"""The row a device waits for, read on PostgreSQL: the run's last visible one since the request."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_target import ConversationKind
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.conversations.run_answers import latest_row_of_run
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

T0 = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)


async def _discussion(db: AsyncSession) -> Conversation:
    user = User(email=f"rows-{uuid4().hex[:8]}@example.com", hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    identity = uuid4()
    conversation = Conversation(
        id=identity,
        runtime_id=identity,
        user_id=user.id,
        kind=ConversationKind.MAIN,
        revision=0,
        title=None,
        title_auto=False,
        message_count=0,
        total_tokens=0,
    )
    db.add(conversation)
    await db.flush()
    return conversation


def _row(
    conversation: Conversation, content: str, at: datetime, *, hidden: bool = False, **meta: object
) -> ConversationMessage:
    return ConversationMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=content,
        message_metadata={"run_id": "run-1", **meta},
        hidden=hidden,
        created_at=at,
    )


async def test_the_last_visible_row_of_the_run_since_the_request(
    async_session: AsyncSession,
) -> None:
    conversation = await _discussion(async_session)
    async_session.add_all(
        [
            _row(conversation, "Quel Paul ?", T0, hitl_question=True),
            _row(conversation, "Paul Martin, alors.", T0 + timedelta(minutes=2)),
            _row(conversation, "note", T0 + timedelta(minutes=3), turn_note=True),
            _row(conversation, "hidden", T0 + timedelta(minutes=4), hidden=True),
            ConversationMessage(
                conversation_id=conversation.id,
                role="assistant",
                content="another run",
                message_metadata={"run_id": "run-2"},
                created_at=T0 + timedelta(minutes=5),
            ),
        ]
    )
    await async_session.flush()

    answer = await latest_row_of_run(
        async_session,
        conversation_id=conversation.id,
        run_id="run-1",
        since=T0 + timedelta(minutes=1),
    )
    whole = await latest_row_of_run(
        async_session, conversation_id=conversation.id, run_id="run-1", since=None
    )
    before = await latest_row_of_run(
        async_session,
        conversation_id=conversation.id,
        run_id="run-1",
        since=T0 + timedelta(minutes=10),
    )

    assert answer is not None and answer.content == "Paul Martin, alors."
    assert whole is not None and whole.content == "Paul Martin, alors."
    assert before is None


async def test_a_question_the_run_stopped_on_is_its_last_row(async_session: AsyncSession) -> None:
    conversation = await _discussion(async_session)
    async_session.add(_row(conversation, "Envoyer ce mail ?", T0, hitl_question=True))
    await async_session.flush()

    row = await latest_row_of_run(
        async_session, conversation_id=conversation.id, run_id="run-1", since=T0
    )

    assert row is not None and (row.message_metadata or {}).get("hitl_question") is True

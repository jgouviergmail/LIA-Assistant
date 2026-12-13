"""The answer a run wrote, found on real PostgreSQL (ADR-406).

The banner's notice about a routine points at the answer its run archived. Only a
visible assistant row of THAT discussion is the answer: a hidden synthetic question,
the person's own words, or another discussion's row never is.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_target import ConversationKind
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.conversations.run_answers import answer_of_run
from src.domains.users.models import User

pytestmark = pytest.mark.integration


async def _conversation(db: AsyncSession, user: User, kind: ConversationKind) -> Conversation:
    conversation = Conversation(
        id=uuid.uuid4(),
        user_id=user.id,
        title=kind.value,
        message_count=0,
        total_tokens=0,
        kind=kind,
    )
    db.add(conversation)
    await db.flush()
    return conversation


async def test_the_answer_is_the_runs_last_visible_assistant_row(
    async_session: AsyncSession,
) -> None:
    user = User(
        email=f"runs-{uuid.uuid4().hex[:8]}@example.com", hashed_password="x", is_active=True
    )
    async_session.add(user)
    await async_session.flush()
    here = await _conversation(async_session, user, ConversationKind.MAIN)
    elsewhere = await _conversation(async_session, user, ConversationKind.SECONDARY)
    rows = [
        ConversationMessage(
            conversation_id=here.id,
            role="user",
            content="question",
            message_metadata={"run_id": "run-1"},
            hidden=True,
        ),
        ConversationMessage(
            conversation_id=here.id,
            role="assistant",
            content="answer",
            message_metadata={"run_id": "run-1"},
        ),
        ConversationMessage(
            conversation_id=elsewhere.id,
            role="assistant",
            content="another discussion",
            message_metadata={"run_id": "run-1"},
        ),
        ConversationMessage(
            conversation_id=here.id,
            role="assistant",
            content="another run",
            message_metadata={"run_id": "run-2"},
        ),
    ]
    async_session.add_all(rows)
    await async_session.flush()

    found = await answer_of_run(async_session, conversation_id=here.id, run_id="run-1")

    assert found is not None and found.id == rows[1].id
    assert await answer_of_run(async_session, conversation_id=here.id, run_id="none") is None

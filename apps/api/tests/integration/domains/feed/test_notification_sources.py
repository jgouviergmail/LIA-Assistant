"""The proactive discussions' window reader and switch, read by the feed (ADR-422)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.proactive_discussions.models import (
    DiscussionOpeningRecord,
    DiscussionPreference,
    DiscussionRun,
)
from src.domains.proactive_discussions.openings import list_openings_since
from src.domains.proactive_discussions.policy_repository import DiscussionPolicyRepository
from src.domains.users.models import User

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


async def _archive(
    session: AsyncSession, owner: User, openings: list[tuple[str, bool, datetime]]
) -> None:
    """Archive one opening per entry: its words, whether its message is hidden, its instant."""
    conversation = Conversation(user_id=owner.id)
    session.add(conversation)
    await session.flush()
    for index, (content, hidden, at) in enumerate(openings):
        run = DiscussionRun(
            user_id=owner.id,
            fence=index,
            policy_revision=0,
            context_epoch=0,
            state="completed",
            claimed_at=at,
        )
        message = ConversationMessage(
            conversation_id=conversation.id, role="assistant", content=content, hidden=hidden
        )
        session.add_all([run, message])
        await session.flush()
        session.add(
            DiscussionOpeningRecord(
                user_id=owner.id,
                run_id=run.id,
                message_id=message.id,
                conversation_id=conversation.id,
                topic="Private topic",
                fingerprint=str(uuid4()),
                content_digest="x",
                references=[],
                # One pending opening per person (a partial unique index): the archived
                # ones of a window are settled.
                state="engaged",
                policy_revision=0,
                context_epoch=0,
                expires_at=at + timedelta(days=1),
                created_at=at,
            )
        )
    await session.flush()


async def test_the_window_holds_only_visible_openings_since_the_instant(
    async_session: AsyncSession, test_user: User
) -> None:
    await _archive(
        async_session,
        test_user,
        [
            ("Too old", False, NOW - timedelta(days=10)),
            ("Recent", False, NOW - timedelta(days=1)),
            ("Hidden", True, NOW - timedelta(hours=2)),
            ("Newest", False, NOW - timedelta(hours=1)),
        ],
    )
    openings, total = await list_openings_since(
        async_session, test_user.id, since=NOW - timedelta(days=2), cap=10
    )
    assert [opening.content for opening in openings] == ["Newest", "Recent"]
    assert total == 2


async def test_the_cap_cuts_the_page_never_the_total(
    async_session: AsyncSession, test_user: User
) -> None:
    await _archive(
        async_session,
        test_user,
        [("First", False, NOW - timedelta(hours=3)), ("Second", False, NOW - timedelta(hours=1))],
    )
    openings, total = await list_openings_since(
        async_session, test_user.id, since=NOW - timedelta(days=1), cap=1
    )
    assert [opening.content for opening in openings] == ["Second"]
    assert total == 2


async def test_the_switch_is_off_until_the_person_turns_it_on_and_reading_it_creates_nothing(
    async_session: AsyncSession, test_user: User
) -> None:
    repository = DiscussionPolicyRepository(async_session)
    assert await repository.is_enabled(test_user.id) is False
    assert await async_session.get(DiscussionPreference, test_user.id) is None
    async_session.add(DiscussionPreference(user_id=test_user.id, enabled=True))
    await async_session.flush()
    assert await repository.is_enabled(test_user.id) is True

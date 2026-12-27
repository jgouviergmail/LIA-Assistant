"""The last file of one format a discussion produced, on real PostgreSQL (ADR-370).

A page made in the turn under way has no message yet: its file alone says it exists. What only
the database can prove: nothing answers from another account, another discussion, another format
or an upload, nor from before the instant asked, nor once its deadline passed; the newest wins,
and two files of one instant still have one answer.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.attachments.models import (
    Attachment,
    AttachmentContentType,
    AttachmentOrigin,
    AttachmentStatus,
)
from src.domains.attachments.repository import AttachmentRepository
from src.domains.conversations.models import Conversation
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)
SINCE = NOW - timedelta(hours=1)
HTML = "text/html"


async def _discussion(session: AsyncSession) -> tuple[UUID, UUID]:
    """An account and its discussion."""
    user = UserFactory.create()
    session.add(user)
    await session.flush()
    conversation = Conversation(user_id=user.id)
    session.add(conversation)
    await session.flush()
    return user.id, conversation.id


async def _file(
    session: AsyncSession, owner: UUID, conversation: UUID | None, **overrides: Any
) -> UUID:
    """A page filed in the discussion, or what the overrides make of it."""
    stored = f"{uuid4()}.html"
    values: dict[str, Any] = {
        "user_id": owner,
        "conversation_id": conversation,
        "original_filename": "page.html",
        "stored_filename": stored,
        "mime_type": HTML,
        "file_size": 3,
        "file_path": f"{owner}/{stored}",
        "content_type": AttachmentContentType.DOCUMENT,
        "origin": AttachmentOrigin.GENERATED_DOCUMENT.value,
        "status": AttachmentStatus.READY,
        "created_at": NOW,
        "expires_at": NOW + timedelta(hours=12),
        **overrides,
    }
    row = Attachment(**values)
    session.add(row)
    await session.flush()
    return row.id


async def _newest(session: AsyncSession, owner: UUID, conversation: UUID) -> UUID | None:
    found = await AttachmentRepository(session).newest_generated_of(
        owner, conversation, HTML, since=SINCE, now=NOW
    )
    return found.id if found is not None else None


class TestTheLastFileADiscussionProduced:
    async def test_the_newest_wins(self, async_session: AsyncSession) -> None:
        owner, conversation = await _discussion(async_session)
        newest = await _file(async_session, owner, conversation)
        await _file(async_session, owner, conversation, created_at=NOW - timedelta(minutes=5))

        assert await _newest(async_session, owner, conversation) == newest

    async def test_two_files_of_one_instant_answer_the_same_one(
        self, async_session: AsyncSession
    ) -> None:
        owner, conversation = await _discussion(async_session)
        first = await _file(async_session, owner, conversation)
        second = await _file(async_session, owner, conversation)

        assert await _newest(async_session, owner, conversation) == max(first, second)

    async def test_a_kept_file_has_no_deadline_to_pass(self, async_session: AsyncSession) -> None:
        owner, conversation = await _discussion(async_session)
        kept = await _file(async_session, owner, conversation, expires_at=None)

        assert await _newest(async_session, owner, conversation) == kept

    async def test_a_file_made_at_the_instant_asked_answers(
        self, async_session: AsyncSession
    ) -> None:
        owner, conversation = await _discussion(async_session)
        first = await _file(async_session, owner, conversation, created_at=SINCE)

        assert await _newest(async_session, owner, conversation) == first

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"mime_type": "application/pdf"}, id="another format"),
            pytest.param({"origin": AttachmentOrigin.UPLOAD.value}, id="an upload"),
            pytest.param({"status": AttachmentStatus.UPLOADED}, id="not ready"),
            pytest.param({"expires_at": NOW - timedelta(minutes=1)}, id="past its deadline"),
            pytest.param({"created_at": SINCE - timedelta(seconds=1)}, id="before the instant"),
            pytest.param({"conversation_id": None}, id="of no discussion"),
        ],
    )
    async def test_nothing_else_answers(
        self, async_session: AsyncSession, overrides: dict[str, Any]
    ) -> None:
        owner, conversation = await _discussion(async_session)
        await _file(async_session, owner, conversation, **overrides)

        assert await _newest(async_session, owner, conversation) is None

    async def test_nothing_of_another_account_or_discussion_answers(
        self, async_session: AsyncSession
    ) -> None:
        owner, conversation = await _discussion(async_session)
        stranger, elsewhere = await _discussion(async_session)
        await _file(async_session, stranger, elsewhere)
        await _file(async_session, stranger, conversation)
        await _file(async_session, owner, elsewhere)

        assert await _newest(async_session, owner, conversation) is None

"""One failed label cannot advance its history or prevent the next label's work."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import mail_sync
from src.domains.rag_spaces.models import RAGMailSource, RAGSpace
from src.domains.users.models import User
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration


async def test_rollback_of_one_source_preserves_its_anchor_and_the_other_source_runs(
    async_session: AsyncSession,
    async_engine: AsyncEngine,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_mail_sync_enabled", True)
    owner = test_user.id
    space = RAGSpace(user_id=owner, name="Independent labels")
    async_session.add(space)
    await async_session.flush()
    async_session.add_all(
        [
            RAGMailSource(
                user_id=owner,
                space_id=space.id,
                label_id=label,
                label_name=label,
                sync_status="completed",
                last_history_id=10,
            )
            for label in ("one", "two")
        ]
    )
    await async_session.commit()

    @asynccontextmanager
    async def context() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    client = AsyncMock()
    client.get_history.side_effect = [
        OSError("controlled provider refusal"),
        {"history": [], "historyId": "20"},
    ]
    monkeypatch.setattr(mail_sync, "get_db_context", context)
    monkeypatch.setattr(mail_sync, "gmail_client_or_none", AsyncMock(return_value=client))

    await mail_sync.index_mail_sources_from_push(owner)

    async with context() as db:
        rows = list(await db.scalars(select(RAGMailSource).where(RAGMailSource.user_id == owner)))
        assert sorted((row.sync_status, row.last_history_id) for row in rows) == [
            ("completed", 20),
            ("error", 10),
        ]
        assert all(row.worker_id is None and row.lease_expires_at is None for row in rows)
        assert all(row.heartbeat_at is None for row in rows)
    assert client.get_history.await_count == 2
    client.get_profile.assert_not_awaited()
    client.close.assert_awaited_once()

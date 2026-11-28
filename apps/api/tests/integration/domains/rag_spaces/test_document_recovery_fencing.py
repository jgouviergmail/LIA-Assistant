"""A recovery scan is a hint, never authority to overwrite a newer document owner."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces import processing, reapers
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGSpace
from src.domains.users.models import User

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "after_scan", ["ready", "error", "renewed", "takeover", "pending", "source"]
)
async def test_reaper_revalidates_the_job_after_its_scan(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    after_scan: str,
) -> None:
    space = RAGSpace(user_id=test_user.id, name="Recovery race")
    async_session.add(space)
    await async_session.flush()
    source = RAGDriveSource(
        user_id=test_user.id,
        space_id=space.id,
        folder_id="recovery-folder",
        folder_name="Recovery",
        sync_status="idle",
    )
    async_session.add(source)
    await async_session.flush()
    document = RAGDocument(
        user_id=test_user.id,
        space_id=space.id,
        drive_source_id=source.id,
        filename="document.txt",
        original_filename="document.txt",
        file_size=10,
        content_type="text/plain",
        status="pending",
    )
    async_session.add(document)
    await async_session.commit()
    document_id = document.id
    jobs = RAGJobsRepository(async_session)
    assert await jobs.claim_document(document_id, "original-worker", 300)
    await async_session.execute(
        text(
            "UPDATE rag_documents SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE id = :id"
        ),
        {"id": document_id},
    )
    assert document_id in await jobs.fetch_recoverable_documents(grace_s=60, limit=100)
    await async_session.commit()

    # A second actor progresses the job after the reaper releases its scan locks.
    changes = {
        "ready": "status = 'ready', worker_id = NULL, lease_expires_at = NULL",
        "error": "status = 'error', worker_id = NULL, lease_expires_at = NULL",
        "renewed": "lease_expires_at = clock_timestamp() + interval '1 minute'",
        "takeover": "worker_id = 'new-owner', lease_expires_at = clock_timestamp() + interval '1 minute'",
        "pending": "status = 'pending', heartbeat_at = clock_timestamp(), worker_id = NULL",
        "source": "status = 'pending', heartbeat_at = clock_timestamp() - interval '1 hour', worker_id = NULL",
    }
    await async_session.execute(
        text(f"UPDATE rag_documents SET {changes[after_scan]} WHERE id = :id"),
        {"id": document_id},
    )
    if after_scan == "source":
        await async_session.execute(
            text(
                "UPDATE rag_drive_sources SET sync_status = 'syncing', lease_expires_at = clock_timestamp() + interval '1 minute' WHERE id = :id"
            ),
            {"id": source.id},
        )
    await async_session.commit()
    await async_session.refresh(document)
    before = (document.status, document.worker_id, document.lease_expires_at, document.attempts)
    await async_session.commit()

    @asynccontextmanager
    async def context() -> AsyncIterator[AsyncSession]:
        yield async_session

    run = AsyncMock(return_value=True)
    monkeypatch.setattr(reapers, "get_db_context", context)
    monkeypatch.setattr(processing, "process_document", run)

    assert await reapers._recover_one(document_id, asyncio.Semaphore(1)) == "skipped"
    await async_session.refresh(document)
    assert (
        document.status,
        document.worker_id,
        document.lease_expires_at,
        document.attempts,
    ) == before
    run.assert_not_awaited()


async def test_a_document_heartbeat_cannot_revive_an_expired_owner(
    async_session: AsyncSession, test_user: User
) -> None:
    space = RAGSpace(user_id=test_user.id, name="Expired owner")
    async_session.add(space)
    await async_session.flush()
    document = RAGDocument(
        user_id=test_user.id,
        space_id=space.id,
        filename="expired.txt",
        original_filename="expired.txt",
        content_type="text/plain",
        file_size=1,
        status="pending",
    )
    async_session.add(document)
    await async_session.commit()
    jobs = RAGJobsRepository(async_session)
    assert await jobs.claim_document(document.id, "expired-worker", 300)
    await async_session.execute(
        text(
            "UPDATE rag_documents SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE id = :id"
        ),
        {"id": document.id},
    )
    await async_session.commit()
    assert not await jobs.heartbeat_document(document.id, "expired-worker", 300)

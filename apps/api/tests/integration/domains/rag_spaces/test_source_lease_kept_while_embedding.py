"""Real source ownership protects an entire embedding batch and stops stale work."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import source_worker_runtime as runtime
from src.domains.rag_spaces.drive_ingest import process_queued
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGMailSource, RAGSpace
from src.domains.rag_spaces.source_worker_lease import (
    SourceAuthority,
    SourceKind,
    SourceLeaseLost,
    SourceWorkerLease,
    source_worker_scope,
)
from src.domains.users.models import User
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration

# A renewal is given one cadence to finish, on a connection it opens itself: at a quarter
# of a second, a busy machine refused owners in good health.
_CADENCE_SECONDS = 1.0


@pytest.mark.parametrize("kind", ["drive", "mail"])
@pytest.mark.parametrize("authority", ["application", "sync"])
@pytest.mark.parametrize("outcome", ["healthy", "expired", "takeover", "completed"])
async def test_source_batch_keeps_only_its_continuous_ownership(
    async_session: AsyncSession,
    async_engine: AsyncEngine,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    kind: SourceKind,
    authority: SourceAuthority,
    outcome: str,
) -> None:
    for flag in (
        "rag_spaces_enabled",
        "rag_spaces_drive_sync_enabled",
        "rag_spaces_mail_sync_enabled",
    ):
        monkeypatch.setattr(settings, flag, True)
    # A background sync must not require the separate application-tools capability.
    monkeypatch.setattr(settings, "application_tools_enabled", authority == "application")
    space = RAGSpace(user_id=test_user.id, name="Continuous source ownership")
    async_session.add(space)
    await async_session.flush()
    source: RAGDriveSource | RAGMailSource
    if kind == "drive":
        source = RAGDriveSource(
            user_id=test_user.id, space_id=space.id, folder_id="root", folder_name="Root"
        )
    else:
        source = RAGMailSource(
            user_id=test_user.id, space_id=space.id, label_id="label", label_name="Label"
        )
    source.worker_id = "original-owner"
    source.sync_status = "syncing"
    source.lease_expires_at = datetime.now(UTC) + timedelta(seconds=5)
    async_session.add(source)
    await async_session.flush()
    document = RAGDocument(
        user_id=test_user.id,
        space_id=space.id,
        filename="pending.txt",
        original_filename="pending.txt",
        file_size=3,
        content_type="text/plain",
        status="pending",
        source_type=kind,
        drive_source_id=source.id if kind == "drive" else None,
        mail_source_id=source.id if kind == "mail" else None,
        created_at=datetime.now(UTC) - timedelta(hours=1),
    )
    async_session.add(document)
    await async_session.commit()
    source_id, document_id = source.id, document.id
    table = source.__tablename__
    scope = SourceWorkerLease(
        kind, source_id, space.id, test_user.id, "original-owner", authority=authority
    )
    enough_renewals = asyncio.Event()
    joined = asyncio.Event()
    published: list[UUID] = []
    renewals = 0
    heartbeat = RAGJobsRepository.heartbeat_source

    @asynccontextmanager
    async def context() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    async def count_renewal(
        repository: RAGJobsRepository,
        identity: UUID,
        ttl: int,
        *,
        table: str,
        worker_id: str | None = None,
    ) -> bool:
        nonlocal renewals
        renewed = await heartbeat(repository, identity, ttl, table=table, worker_id=worker_id)
        renewals += 1
        if renewals >= 3:
            enough_renewals.set()
        return renewed

    async def embed(*, document_id: UUID) -> bool:
        try:
            if outcome != "healthy":
                changes = {
                    "expired": "lease_expires_at = clock_timestamp() - interval '1 second'",
                    "takeover": "worker_id = 'successor'",
                    "completed": "sync_status = 'completed', worker_id = NULL, lease_expires_at = NULL",
                }
                async with context() as db:
                    await db.execute(
                        text(f"UPDATE {table} SET {changes[outcome]} WHERE id = :id"),
                        {"id": source_id},
                    )
            await enough_renewals.wait()
            published.append(document_id)
            return True
        finally:
            joined.set()

    monkeypatch.setattr(runtime, "get_db_context", context)
    monkeypatch.setattr(runtime, "_heartbeat_interval", lambda: _CADENCE_SECONDS)
    monkeypatch.setattr(RAGJobsRepository, "heartbeat_source", count_renewal)
    with source_worker_scope(scope):
        work = process_queued(
            [{"document_id": document_id}],
            source_id=source_id,
            source_table=table,
            processor=embed,
            counter=MagicMock(),
        )
        if outcome == "healthy":
            assert await asyncio.wait_for(work, 10) == (1, 0)
        else:
            with pytest.raises(SourceLeaseLost):
                await asyncio.wait_for(work, 10)
    assert joined.is_set()
    assert published == ([document_id] if outcome == "healthy" else [])
    async with context() as db:
        jobs = RAGJobsRepository(db)
        if outcome == "healthy":
            assert source_id not in await jobs.fetch_recoverable_sources(100, table=table)
            assert document_id not in await jobs.fetch_recoverable_documents(60, 100)
        current = await db.get(type(source), source_id)
        assert current is not None
        if outcome == "takeover":
            assert current.worker_id == "successor"
        elif outcome == "completed":
            assert current.sync_status == "completed"

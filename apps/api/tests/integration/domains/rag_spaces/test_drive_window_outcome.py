"""A Drive window settles explicit results and counts real ready rows on PostgreSQL."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.rag_spaces import drive_push
from src.domains.rag_spaces.drive_changes import SourceRoute, TouchedSource
from src.domains.rag_spaces.drive_ingest import IngestResult
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGSpace
from src.domains.rag_spaces.source_worker_lease import background_source_lease
from src.domains.rag_spaces.source_worker_runtime import run_source_worker
from src.domains.users.models import User
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("provider", ["google_drive", "microsoft_onedrive"])
@pytest.mark.parametrize("outcome", ["success", "ingestion", "embedding", "raised"])
async def test_window_completion_requires_success_and_counts_ready_rows(
    async_session: AsyncSession,
    async_engine: AsyncEngine,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    outcome: str,
) -> None:
    for flag in ("rag_spaces_enabled", "rag_spaces_drive_sync_enabled"):
        monkeypatch.setattr(settings, flag, True)
    owner = test_user.id
    space = RAGSpace(user_id=owner, name="Drive window")
    async_session.add(space)
    await async_session.flush()
    source = RAGDriveSource(
        user_id=owner,
        space_id=space.id,
        folder_id="root",
        folder_name="Root",
        folder_ids=["root"],
        provider=provider,
        sync_status="syncing",
        synced_file_count=99,
    )
    async_session.add(source)
    await async_session.flush()
    lease = background_source_lease("drive", source.id, space.id, owner)
    source.worker_id = lease.worker_id
    source.lease_expires_at = datetime.now(UTC) + timedelta(
        seconds=settings.rag_job_lease_ttl_seconds
    )
    for index, status in enumerate(("ready", "ready", "pending")):
        async_session.add(
            RAGDocument(
                user_id=owner,
                space_id=space.id,
                drive_source_id=source.id,
                source_type="drive",
                drive_file_id=f"document-{index}",
                filename=f"file-{index}.txt",
                original_filename="File",
                file_size=3,
                content_type="text/plain",
                status=status,
            )
        )
    await async_session.commit()
    route = SourceRoute.of(source)

    @asynccontextmanager
    async def context() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    client = MagicMock()
    client.close = AsyncMock()
    monkeypatch.setattr(drive_push, "get_db_context", context)
    monkeypatch.setattr(drive_push, "drive_client_of", lambda *args: client)
    monkeypatch.setattr(
        drive_push,
        "ingest_drive_file",
        AsyncMock(
            return_value=IngestResult(
                "failed" if outcome == "ingestion" else "queued",
                {"document_id": route.id},
            )
        ),
    )
    process = AsyncMock(return_value=(0, 1) if outcome == "embedding" else (1, 0))
    if outcome == "raised":
        process.side_effect = OSError("controlled indexing refusal")
    monkeypatch.setattr(drive_push, "process_queued", process)
    entry = TouchedSource(
        source=route,
        changes=[{"fileId": "document-0", "file": {"id": "document-0", "mimeType": "text/plain"}}],
        folder_ids=["root", "new-folder"],
    )
    await run_source_worker(
        lease,
        partial(
            drive_push._apply,
            owner,
            ConnectorCredentials(access_token="synthetic"),
            entry,
        ),
    )

    async with context() as db:
        row = await db.get(RAGDriveSource, route.id)
        assert row is not None
        assert row.sync_status == ("completed" if outcome == "success" else "error")
        assert row.worker_id is None and row.lease_expires_at is None
        assert row.heartbeat_at is None
        if outcome != "raised":
            assert row.synced_file_count == 2
        assert row.folder_ids == (["root", "new-folder"] if outcome == "success" else ["root"])
    client.close.assert_awaited_once()

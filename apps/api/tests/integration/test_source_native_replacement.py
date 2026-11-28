"""Native revision staging retains the serving row and bytes through SQL uncertainty."""

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import drive_ingest
from src.domains.rag_spaces.drive_ingest import create_pending_document
from src.domains.rag_spaces.file_models import RAGFileIntent, RAGFileStatus
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGSpace
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    SourceWorkerLease,
    source_worker_scope,
)
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.domains.users.models import User
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "ack", ["known", "failed", "lost", "cancelled", "write_failed", "active_job"]
)
async def test_native_revision_staging_keeps_the_serving_version_across_sql_ack(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    ack: str,
) -> None:
    for flag in (
        "application_tools_enabled",
        "rag_spaces_enabled",
        "rag_spaces_mail_sync_enabled",
        "rag_spaces_drive_sync_enabled",
    ):
        monkeypatch.setattr(settings, flag, True)
    owner = test_user.id
    space = RAGSpace(user_id=owner, name="Destination")
    async_session.add(space)
    await async_session.flush()
    space_id = space.id
    token = f"native-{uuid4()}"
    source = RAGDriveSource(
        user_id=owner,
        space_id=space_id,
        folder_id="root",
        folder_name="Root",
        sync_status="syncing",
        worker_id=token,
    )
    async_session.add(source)
    await async_session.flush()
    source_id = source.id
    await async_session.execute(
        text(
            "UPDATE rag_drive_sources SET lease_expires_at = clock_timestamp() + interval '1 minute' WHERE id = :id"
        ),
        {"id": str(source_id)},
    )
    document = RAGDocument(
        user_id=owner,
        space_id=space_id,
        drive_source_id=source_id,
        drive_file_id="remote",
        filename="old.txt",
        original_filename="old.txt",
        file_size=3,
        content_type="text/plain",
        status="ready",
    )
    async_session.add(document)
    await async_session.flush()
    old_id = document.id
    await async_session.commit()
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    old_file = stored_file_path(owner, space_id, "old.txt")
    old_file.parent.mkdir(parents=True)
    old_file.write_bytes(b"old")
    original = async_session.commit

    async def acknowledgement() -> None:
        assert old_file.read_bytes() == b"old"
        if ack == "failed":
            raise OSError("controlled SQL failure")
        await original()
        if ack == "lost":
            raise OSError("controlled acknowledgement loss")
        if ack == "cancelled":
            raise asyncio.CancelledError()

    monkeypatch.setattr(async_session, "commit", acknowledgement)
    if ack == "write_failed":

        def failed_write(path: Path, content: bytes) -> None:
            path.write_bytes(content[:1])
            raise OSError("controlled partial file write")

        monkeypatch.setattr(drive_ingest, "_write_stored_file", failed_write)
    elif ack == "active_job":
        await async_session.execute(
            text("UPDATE rag_documents SET status = 'processing' WHERE id = :id"),
            {"id": str(old_id)},
        )
    scope = SourceWorkerLease(
        kind="drive", source_id=source_id, space_id=space_id, actor_id=owner, worker_id=token
    )
    with source_worker_scope(scope):
        if ack == "known":
            created = await create_pending_document(
                async_session,
                space_id=space_id,
                user_id=owner,
                content=b"new",
                extension=".txt",
                original_name="new.txt",
                content_type="text/plain",
                source_fields={"drive_source_id": source_id, "drive_file_id": "remote"},
                replaces=document,
            )
            assert created["document_id"] == old_id
        else:
            with pytest.raises((OSError, asyncio.CancelledError, SourceLeaseLost)):
                await create_pending_document(
                    async_session,
                    space_id=space_id,
                    user_id=owner,
                    content=b"new",
                    extension=".txt",
                    original_name="new.txt",
                    content_type="text/plain",
                    source_fields={"drive_source_id": source_id, "drive_file_id": "remote"},
                    replaces=document,
                )
            await async_session.rollback()
    rows = list(
        (
            await async_session.scalars(select(RAGDocument).where(RAGDocument.space_id == space_id))
        ).all()
    )
    assert len(rows) == 1
    assert rows[0].id == old_id
    assert old_file.read_bytes() == b"old"
    intents = list(
        await async_session.scalars(select(RAGFileIntent).where(RAGFileIntent.space_id == space_id))
    )
    if ack == "known":
        staged = [path for path in old_file.parent.iterdir() if path != old_file]
        assert len(staged) == 1 and staged[0].read_bytes() == b"new"
        assert len(intents) == 1 and intents[0].status == RAGFileStatus.WRITING
        assert intents[0].filename == staged[0].name
    else:
        # A replacement has not published its candidate in this transaction.
        # Even a lost ACK is reconciled against that durable ownership fact.
        assert list(old_file.parent.iterdir()) == [old_file]
        assert not intents

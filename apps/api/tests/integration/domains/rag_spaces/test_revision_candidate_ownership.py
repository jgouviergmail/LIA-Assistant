"""A superseded revision retires only the candidate no successor is using."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.drive_ingest import create_pending_document
from src.domains.rag_spaces.file_models import RAGFileIntent
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGSpace
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("same_candidate", [True, False], ids=["same-file", "other-file"])
async def test_closed_revision_preserves_only_its_successors_actual_candidate(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    same_candidate: bool,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Revision ownership")
        db.add(space)
        await db.flush()
        source = RAGDriveSource(
            user_id=owner, space_id=space.id, folder_id="folder", folder_name="Folder"
        )
        db.add(source)
        await db.flush()
        previous = RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename="serving.txt",
            original_filename="Document.txt",
            file_size=3,
            content_type="text/plain",
            status="ready",
            source_type="drive",
            drive_source_id=source.id,
            drive_file_id="remote-file",
        )
        db.add(previous)
        await db.commit()
        original = stored_file_path(owner, space.id, previous.filename)
        original.parent.mkdir(parents=True)
        original.write_bytes(b"old")
        candidates = []
        for number in range(1 if same_candidate else 2):
            kwargs = await create_pending_document(
                db,
                space_id=space.id,
                user_id=owner,
                content=f"candidate {number}".encode(),
                extension=".txt",
                original_name="Document.txt",
                content_type="text/plain",
                source_fields={
                    "source_type": "drive",
                    "drive_source_id": source.id,
                    "drive_file_id": "remote-file",
                },
                replaces=previous,
            )
            candidates.append(kwargs["replacement"])
        first = candidates[0]
        successor = candidates[-1].fresh_claim()
        assert await first.claim(db)
        await db.execute(
            update(RAGDocument)
            .where(RAGDocument.id == previous.id)
            .values(
                lease_expires_at=datetime.now(UTC) - timedelta(seconds=1),
                updated_at=RAGDocument.updated_at,
            )
        )
        await db.commit()
        assert await successor.claim(db)

    await first.close(published=False, retirement_id=None)
    first_path = stored_file_path(owner, first.space_id, first.filename)
    successor_path = stored_file_path(owner, successor.space_id, successor.filename)
    assert first_path.exists() is same_candidate
    assert successor_path.exists()
    await successor.renew()
    async with AsyncSession(async_engine) as db:
        tickets = list(
            await db.scalars(select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner))
        )
        assert tickets == [successor.file_ticket.id]
    await successor.close(published=False, retirement_id=None)
    assert not successor_path.exists()
    assert original.read_bytes() == b"old"

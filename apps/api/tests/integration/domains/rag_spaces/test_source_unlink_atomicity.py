"""Unlinking a source retires its whole selected set at one SQL commit point."""

from pathlib import Path
from typing import Literal
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.drive_sync import RAGDriveSyncService
from src.domains.rag_spaces.mail_source_service import RAGMailSyncService
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGMailSource, RAGSpace
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("kind", ["drive", "mail"])
@pytest.mark.parametrize("outcome", ["success", "rollback", "ack_lost"])
async def test_source_unlink_keeps_files_until_one_whole_set_commit(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    kind: Literal["drive", "mail"],
    outcome: Literal["success", "rollback", "ack_lost"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Atomic source removal")
        db.add(space)
        await db.flush()
        source: RAGDriveSource | RAGMailSource
        if kind == "drive":
            source = RAGDriveSource(
                user_id=owner, space_id=space.id, folder_id="root", folder_name="Root"
            )
        else:
            source = RAGMailSource(
                user_id=owner, space_id=space.id, label_id="label", label_name="Label"
            )
        db.add(source)
        await db.flush()
        source_id, space_id = source.id, space.id
        paths = []
        for index in range(2):
            filename = f"original-{index}.txt"
            document = RAGDocument(
                user_id=owner,
                space_id=space_id,
                drive_source_id=source_id if kind == "drive" else None,
                mail_source_id=source_id if kind == "mail" else None,
                source_type=kind,
                filename=filename,
                original_filename=filename,
                file_size=4,
                content_type="text/plain",
                status="ready",
            )
            db.add(document)
            path = stored_file_path(owner, space_id, filename)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"kept")
            paths.append(path)
        await db.commit()
        real_commit = db.commit
        commits = 0

        async def observed_commit() -> None:
            nonlocal commits
            commits += 1
            # Before acknowledgement, even a future successful commit owns no unlink.
            assert all(path.read_bytes() == b"kept" for path in paths)
            # Commit flushes pending ORM deletes before asking PostgreSQL to commit.
            await db.flush()
            # A source unlink has one transition, never one commit per document.
            assert await db.get(type(source), source_id) is None
            assert not await db.scalar(
                select(func.count(RAGDocument.id)).where(RAGDocument.space_id == space_id)
            )
            if outcome != "rollback":
                await real_commit()
            if outcome != "success":
                raise ConnectionError("simulated commit acknowledgement failure")

        monkeypatch.setattr(db, "commit", observed_commit)

        async def unlink() -> None:
            if kind == "drive":
                await RAGDriveSyncService(db).unlink_folder(
                    space_id, source_id, owner, delete_documents=True
                )
            else:
                await RAGMailSyncService(db).unlink_label(
                    space_id, source_id, owner, delete_documents=True
                )

        if outcome == "success":
            await unlink()
        else:
            with pytest.raises(ConnectionError, match="simulated commit"):
                await unlink()
        assert commits == 1
        await db.rollback()
        async with AsyncSession(async_engine) as observer:
            remaining = await observer.scalar(
                select(func.count(RAGDocument.id)).where(RAGDocument.space_id == space_id)
            )
            assert remaining == (2 if outcome == "rollback" else 0)
            assert (await observer.get(type(source), source_id) is not None) == (
                outcome == "rollback"
            )
        assert all(path.exists() == (outcome != "success") for path in paths)

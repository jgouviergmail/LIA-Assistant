"""The scan of lost originals reads real rows and real files (ADR-395 §7).

What only the database and the disk can prove: every personal document is read
across pages (the keyset never skips nor repeats a row), a system space —
rebuilt from ``docs/knowledge`` at boot — is never reported, a file on disk
reads as present, and the documents of one linked folder make ONE source,
asked again for each lost file by the id the drive knows it by.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import original_restoration
from src.domains.rag_spaces.models import (
    RAGDocument,
    RAGDocumentSourceType,
    RAGDocumentStatus,
    RAGDriveSource,
    RAGSpace,
)
from src.domains.rag_spaces.original_restoration import scan_lost_originals
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


@pytest.fixture
def scanning(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The scan's sessions are the test's (its rows roll back), its root a temp dir."""

    @asynccontextmanager
    async def _session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(original_restoration, "get_db_context", _session)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    return tmp_path


def _document(space: RAGSpace, name: str, source_type: str, **source: object) -> RAGDocument:
    return RAGDocument(
        space_id=space.id,
        user_id=space.user_id,
        filename=name,
        original_filename=name,
        file_size=4,
        content_type="text/plain",
        status=RAGDocumentStatus.READY,
        source_type=source_type,
        **source,
    )


async def test_every_personal_document_is_read_and_sorted_by_its_way_back(
    async_session: AsyncSession, scanning: Path
) -> None:
    baseline = await scan_lost_originals(page_size=2)
    owner = UserFactory.create()
    async_session.add(owner)
    await async_session.flush()
    space = RAGSpace(name="Health", user_id=owner.id, is_active=True)
    system = RAGSpace(name="LIA guide", user_id=None, is_active=True, is_system=True)
    async_session.add_all([space, system])
    await async_session.flush()
    folder = RAGDriveSource(
        space_id=space.id, user_id=owner.id, folder_id="folder-1", folder_name="Scans"
    )
    async_session.add(folder)
    await async_session.flush()
    documents = [
        _document(space, "kept.txt", RAGDocumentSourceType.UPLOAD),
        _document(space, "lost-upload.txt", RAGDocumentSourceType.UPLOAD),
        _document(
            space,
            "lost-drive-1.txt",
            RAGDocumentSourceType.DRIVE,
            drive_source_id=folder.id,
            drive_file_id="drive-file-1",
        ),
        _document(
            space,
            "lost-drive-2.txt",
            RAGDocumentSourceType.DRIVE,
            drive_source_id=folder.id,
            drive_file_id="drive-file-2",
        ),
        _document(space, "lost-minutes.md", RAGDocumentSourceType.MEETING),
    ]
    # Rebuilt at boot from the repository's own files: never a lost original.
    guide = RAGDocument(
        space_id=system.id,
        user_id=None,
        filename="guide.md",
        original_filename="guide.md",
        file_size=4,
        content_type="text/markdown",
        status=RAGDocumentStatus.READY,
    )
    async_session.add_all([*documents, guide])
    await async_session.commit()
    directory = scanning / str(owner.id) / str(space.id)
    directory.mkdir(parents=True)
    (directory / "kept.txt").write_bytes(b"kept")

    scan = await scan_lost_originals(page_size=2)

    assert scan.checked - baseline.checked == 5
    assert scan.accounts - baseline.accounts == 1
    lost = {
        kind: scan.lost_by_source.get(kind, 0) - baseline.lost_by_source.get(kind, 0)
        for kind in ("upload", "drive", "meeting")
    }
    assert lost == {"upload": 1, "drive": 2, "meeting": 1}
    mine = [source for source in scan.sources if source.user_id == owner.id]
    assert [(source.source_type, source.source_id, source.space_id) for source in mine] == [
        ("drive", folder.id, space.id)
    ]
    # Each lost file is asked again by the id the drive knows it by.
    assert sorted(mine[0].item_ids) == ["drive-file-1", "drive-file-2"]
    assert [lost.document_id for lost in scan.reprojections if lost.user_id == owner.id] == [
        documents[4].id
    ]
    assert scan.left_to_person - baseline.left_to_person == 1

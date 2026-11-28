"""Real upload and move transactions publish complete files within the admitted scope."""

import threading
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest
from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers

from src.core.config import settings
from src.core.constants import RAG_SPACES_EMBEDDING_DIMENSIONS_DEFAULT
from src.domains.rag_spaces import document_ops, drive_ingest, upload_storage
from src.domains.rag_spaces.file_models import RAGFileIntent
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGSpace
from src.domains.rag_spaces.schemas import RAGDocumentMoveRequest
from src.domains.rag_spaces.service import RAGSpaceService
from src.domains.users.models import User
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration


async def test_source_document_is_published_pending_with_its_complete_original(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    space = RAGSpace(user_id=test_user.id, name="Source originals")
    async_session.add(space)
    await async_session.commit()
    queued = await drive_ingest.create_pending_document(
        async_session,
        user_id=test_user.id,
        space_id=space.id,
        content=b"Source content",
        extension=".txt",
        original_name="Source.txt",
        content_type="text/plain",
        source_fields={"source_type": "drive", "drive_file_id": "source-fixture"},
    )
    document = await async_session.get(RAGDocument, queued["document_id"], populate_existing=True)
    assert document is not None and document.status == "pending" and document.worker_id is None
    assert document.drive_file_id == "source-fixture"
    assert document.filename == queued["filename"]
    assert (
        tmp_path / str(test_user.id) / str(space.id) / document.filename
    ).read_bytes() == b"Source content"
    assert (
        await async_session.scalar(
            select(RAGFileIntent.id).where(RAGFileIntent.user_id == test_user.id)
        )
        is None
    )


@pytest.mark.parametrize(
    ("filename", "mime", "resolved"),
    [
        ("notes.txt", "text/plain", "text/plain"),
        ("notes.md", "application/octet-stream", "text/markdown"),
        ("notes.md", None, "text/markdown"),
    ],
)
async def test_upload_publishes_complete_bytes_with_directory_and_write_off_loop(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    filename: str,
    mime: str | None,
    resolved: str,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    space = RAGSpace(user_id=test_user.id, name="Uploaded originals")
    async_session.add(space)
    await async_session.commit()
    calls: dict[str, int] = {}
    actual_directory, actual_write = (
        upload_storage._space_directory,
        upload_storage._write,
    )

    def directory(root: str, owner: UUID, space_id: UUID) -> Path:
        calls["directory"] = threading.get_ident()
        return actual_directory(root, owner, space_id)

    def write(path: Path, content: bytes) -> int:
        calls["write"] = threading.get_ident()
        return actual_write(path, content)

    monkeypatch.setattr(upload_storage, "_space_directory", directory)
    monkeypatch.setattr(upload_storage, "_write", write)
    content = b"# Complete original"
    document = await RAGSpaceService(async_session).upload_document(
        space.id,
        test_user.id,
        UploadFile(
            filename=filename,
            file=BytesIO(content),
            headers=Headers({"content-type": mime}) if mime is not None else Headers(),
        ),
    )
    assert set(calls) == {"directory", "write"}
    assert threading.get_ident() not in calls.values()
    assert document.content_type == resolved and document.status == "pending"
    assert document.original_filename == filename and document.file_size == len(content)
    assert document.space_id == space.id and document.user_id == test_user.id
    path = tmp_path / str(test_user.id) / str(space.id) / document.filename
    assert path.read_bytes() == content
    assert (
        await async_session.scalar(select(RAGDocument.id).where(RAGDocument.id == document.id))
        == document.id
    )
    assert (
        await async_session.scalar(
            select(RAGFileIntent.id).where(RAGFileIntent.user_id == test_user.id)
        )
        is None
    )


async def test_move_deduplicates_ids_and_keeps_files_until_the_rows_and_chunks_commit(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = test_user.id
    source, target = RAGSpace(user_id=owner, name="Source"), RAGSpace(user_id=owner, name="Target")
    async_session.add_all([source, target])
    await async_session.flush()
    documents = [
        RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename=f"{index}.txt",
            original_filename=f"{index}.txt",
            file_size=4,
            content_type="text/plain",
            status="ready",
        )
        for index, space in enumerate((source, source, target))
    ]
    async_session.add_all(documents)
    await async_session.flush()
    chunk = RAGChunk(
        user_id=owner,
        space_id=source.id,
        document_id=documents[0].id,
        chunk_index=0,
        content="Indexed original",
        embedding=[0.0] * RAG_SPACES_EMBEDDING_DIMENSIONS_DEFAULT,
        embedding_model="storage-proof",
    )
    async_session.add(chunk)
    await async_session.commit()
    service = RAGSpaceService(async_session)
    target_count = await service.doc_repo.count_for_space(target.id)
    monkeypatch.setattr(settings, "rag_spaces_max_docs_per_space", target_count + 1)
    paths = [tmp_path / str(owner) / str(doc.space_id) / doc.filename for doc in documents]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"data")
    first, second = documents[:2]
    destination = tmp_path / str(owner) / str(target.id) / first.filename
    actual_commit = async_session.commit
    publications = 0

    async def commit() -> None:
        nonlocal publications
        assert paths[0].read_bytes() == destination.read_bytes() == b"data"
        assert (
            await async_session.scalar(select(RAGChunk.space_id).where(RAGChunk.id == chunk.id))
            == target.id
        )
        publications += 1
        await actual_commit()

    monkeypatch.setattr(async_session, "commit", commit)
    result = await document_ops.move_documents(
        service,
        source.id,
        owner,
        RAGDocumentMoveRequest(ids=[first.id, first.id, second.id], target_space_id=target.id),
    )
    assert result.done == [first.id]
    assert [(row.id, row.code) for row in result.skipped] == [
        (second.id, "document_limit_exceeded")
    ]
    assert publications == 1
    assert not paths[0].exists() and destination.read_bytes() == b"data"
    assert paths[1].read_bytes() == paths[2].read_bytes() == b"data"
    assert (
        await async_session.scalar(select(RAGDocument.space_id).where(RAGDocument.id == first.id))
        == target.id
    )
    assert (
        await async_session.scalar(select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner))
        is None
    )

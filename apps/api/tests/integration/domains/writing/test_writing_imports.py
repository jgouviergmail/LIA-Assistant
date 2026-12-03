"""A space's document, or a drive's file, opened in Rédaction (owner request 2026-12-03).

What must hold, on real PostgreSQL: the copy is the person's own draft, read from the space's
stored ORIGINAL (never its extracted text) or from the drive's bytes, under the import's own
format rules; a space or a document of another account does not exist for the caller; a document
whose original is gone says so by its code (ADR-395); a replay of the same command opens the same
draft; a format Rédaction does not edit is refused by the import's own code.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.users.models import User
from src.domains.workbench.files_service import DriveDownload
from src.domains.workbench.schemas.files import DownloadQuery
from src.domains.writing import router
from src.domains.writing.schemas import ImportDriveFile, ImportKnowledgeDocument
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

NOTE = "# Plan du trimestre\n\nTrois chantiers, dans cet ordre.\n"
#: A short session on the test's engine, as the routes open theirs.
Sessions = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@pytest.fixture
def sessions(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Sessions:
    monkeypatch.setattr(settings, "writing_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db, db.begin():
            yield db

    monkeypatch.setattr(router, "get_db_context", session)
    return session


async def _people(
    async_engine: AsyncEngine, committed: list[UUID], session: Sessions
) -> tuple[User, User]:
    owner = await commit_owner(async_engine, committed)
    other = await commit_owner(async_engine, committed)
    async with session() as db:
        author, stranger = await db.get(User, owner), await db.get(User, other)
    assert author is not None and stranger is not None
    return author, stranger


async def _space_document(
    session: Sessions, owner: UUID, root: Path, stored: bytes | None
) -> tuple[UUID, UUID]:
    """One space of the owner's holding one document, its original stored when given."""
    space_id, document_id = uuid4(), uuid4()
    async with session() as db:
        db.add(RAGSpace(id=space_id, name="Notes", user_id=owner, is_active=False))
        await db.flush()
        db.add(
            RAGDocument(
                id=document_id,
                space_id=space_id,
                user_id=owner,
                filename=f"{document_id}.md",
                original_filename="Plan du trimestre.md",
                file_size=len(stored or b""),
                content_type="text/markdown",
                status=RAGDocumentStatus.READY,
                embedding_model="models/gemini-embedding-001",
            )
        )
    if stored is not None:
        folder = root / str(owner) / str(space_id)
        folder.mkdir(parents=True)
        (folder / f"{document_id}.md").write_bytes(stored)
    return space_id, document_id


async def test_a_space_document_opens_as_the_owner_s_own_draft(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    sessions: Sessions,
    tmp_path: Path,
) -> None:
    author, stranger = await _people(async_engine, committed_user_ids, sessions)
    # A paused space: opening its document activates nothing.
    space_id, document_id = await _space_document(sessions, author.id, tmp_path, NOTE.encode())
    request = ImportKnowledgeDocument(
        command_id=uuid4(), space_id=space_id, document_id=document_id
    )

    with pytest.raises(BaseAPIException) as hidden:
        await router.import_knowledge_document(request, stranger)
    assert hidden.value.status_code == 404
    draft = await router.import_knowledge_document(request, author)
    replay = await router.import_knowledge_document(request, author)

    assert draft.document.id == replay.document.id
    assert (draft.document.format, draft.document.title) == ("md", "Plan du trimestre")
    assert draft.text == NOTE
    reopened = await router.read_document(draft.document.id, None, author)
    assert reopened.text == NOTE


async def test_a_space_document_whose_original_is_gone_says_so(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    sessions: Sessions,
    tmp_path: Path,
) -> None:
    author, _ = await _people(async_engine, committed_user_ids, sessions)
    space_id, document_id = await _space_document(sessions, author.id, tmp_path, None)

    with pytest.raises(BaseAPIException) as missing:
        await router.import_knowledge_document(
            ImportKnowledgeDocument(command_id=uuid4(), space_id=space_id, document_id=document_id),
            author,
        )

    assert missing.value.status_code == 404
    assert missing.value.detail == {"code": "document_file_missing"}


def _drive(
    files: dict[str, DriveDownload],
) -> Callable[[UUID, DownloadQuery], Awaitable[DriveDownload]]:
    async def download(user_id: UUID, query: DownloadQuery) -> DriveDownload:
        return files[query.id]

    return download


async def test_a_drive_file_opens_as_a_draft_and_an_unedited_format_is_refused(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    sessions: Sessions,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    author, _ = await _people(async_engine, committed_user_ids, sessions)
    monkeypatch.setattr(
        router,
        "download_file",
        _drive(
            {
                "note": DriveDownload(NOTE.encode(), "plan.md", "text/markdown"),
                "photo": DriveDownload(b"\x89PNG\r\n\x1a\n", "photo.png", "image/png"),
            }
        ),
    )

    draft = await router.import_drive_file(
        ImportDriveFile(command_id=uuid4(), file_id="note"), author
    )
    with pytest.raises(BaseAPIException) as refused:
        await router.import_drive_file(ImportDriveFile(command_id=uuid4(), file_id="photo"), author)

    assert (draft.document.format, draft.document.title, draft.text) == ("md", "plan", NOTE)
    assert refused.value.status_code == 415

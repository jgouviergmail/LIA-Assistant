"""Bookmark rows and their file effects survive rollback, process gaps and lost commit ACKs."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.bookmarks import indexing
from src.domains.bookmarks.models import MessageBookmark
from src.domains.bookmarks.repository import BookmarkRepository
from src.domains.bookmarks.service import BookmarkService
from src.domains.rag_spaces.file_lifecycle import cleanup_retired_files
from src.domains.rag_spaces.file_models import RAGFileIntent
from src.domains.rag_spaces.models import RAGDocument, RAGSpace
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _seed(db: AsyncSession, owner: UUID, *, projected: bool) -> tuple[UUID, Path | None]:
    space = RAGSpace(user_id=owner, name="Kept answers", kind="bookmarks")
    db.add(space)
    await db.flush()
    document, path = None, None
    if projected:
        document = RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename="kept.md",
            original_filename="Kept.md",
            file_size=4,
            content_type="text/markdown",
            status="ready",
            source_type="bookmark",
        )
        db.add(document)
        await db.flush()
        path = stored_file_path(owner, space.id, document.filename)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"kept")
    bookmark = MessageBookmark(
        user_id=owner,
        content="Kept answer",
        answered_at=datetime.now(UTC),
        rag_document_id=document.id if document else None,
        index_state="indexed" if document else None,
    )
    db.add(bookmark)
    await db.commit()
    return bookmark.id, path


@pytest.mark.parametrize("outcome", ["rollback", "ack_lost", "success"])
async def test_bookmark_deletion_retires_its_file_in_the_same_commit(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    outcome: Literal["rollback", "ack_lost", "success"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        identity, path = await _seed(db, owner, projected=True)
        assert path is not None
        await BookmarkService(db).remove(owner, identity, commit=False)
        assert path.read_bytes() == b"kept"
        if outcome == "rollback":
            await db.rollback()
        elif outcome == "ack_lost":

            async def lose_acknowledgement() -> None:
                await db.commit()
                raise ConnectionError("Controlled lost commit acknowledgement")

            with pytest.raises(ConnectionError):
                await lose_acknowledgement()
        else:
            await db.commit()
        async with AsyncSession(async_engine) as observer:
            pending = list(
                await observer.scalars(
                    select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner)
                )
            )
            assert bool(pending) is (outcome != "rollback")
        # The caller may disappear before it can start physical cleanup.
        await cleanup_retired_files()
        assert path.exists() is (outcome == "rollback")


@pytest.mark.parametrize("ack_lost", [False, True])
async def test_new_projection_is_published_with_its_bookmark_and_survives_unknown_ack(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    ack_lost: bool,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        identity, _ = await _seed(db, owner, projected=False)

    async def allowed() -> bool:
        return True

    async def affordable(_owner: UUID) -> bool:
        return False

    monkeypatch.setattr(indexing, "_capabilities_allow", allowed)
    monkeypatch.setattr(indexing, "spend_blocked", affordable)
    real_settle, real_commit = BookmarkRepository.set_index_state, AsyncSession.commit
    publishing: AsyncSession | None = None
    observed: list[int] = []
    lost = False

    async def settle(
        repository: BookmarkRepository,
        bookmark_id: UUID,
        *,
        state: str,
        rag_document_id: UUID | None = None,
        indexed_at: datetime | None = None,
    ) -> int:
        nonlocal publishing
        if bookmark_id == identity and rag_document_id is not None:
            publishing = repository.db
            async with AsyncSession(async_engine) as observer:
                observed.append(
                    int(
                        await observer.scalar(
                            select(func.count())
                            .select_from(RAGDocument)
                            .where(RAGDocument.user_id == owner)
                        )
                        or 0
                    )
                )
        return await real_settle(
            repository,
            bookmark_id,
            state=state,
            rag_document_id=rag_document_id,
            indexed_at=indexed_at,
        )

    async def commit(session: AsyncSession) -> None:
        nonlocal lost
        await real_commit(session)
        if ack_lost and session is publishing and not lost:
            lost = True
            raise ConnectionError("Controlled unknown projection commit")

    monkeypatch.setattr(BookmarkRepository, "set_index_state", settle)
    monkeypatch.setattr(AsyncSession, "commit", commit)
    if ack_lost:
        with pytest.raises(ConnectionError):
            await indexing._prepare(identity)
    else:
        assert await indexing._prepare(identity) is not None
    async with AsyncSession(async_engine) as observer:
        bookmark = await observer.get(MessageBookmark, identity)
        assert bookmark is not None and bookmark.rag_document_id is not None
        document = await observer.get(RAGDocument, bookmark.rag_document_id)
        assert document is not None
        assert stored_file_path(owner, document.space_id, document.filename).is_file()
    assert observed == [0], "An unlinked document was visible before the bookmark publication"

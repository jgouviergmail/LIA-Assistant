"""SQL retirement survives lost acknowledgements and joins a cancelled physical batch."""

import asyncio
from pathlib import Path
from threading import Event
from typing import Literal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import drive_ingest
from src.domains.rag_spaces.file_lifecycle import abandon_file, cleanup_retired_files, reserve_file
from src.domains.rag_spaces.file_models import RAGFileIntent
from src.domains.rag_spaces.file_repository import RAGFileOwnershipLost, RAGFileRepository
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGSpace
from src.domains.rag_spaces.service import RAGSpaceService
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _documents(
    db: AsyncSession, owner: UUID
) -> tuple[RAGSpace, list[RAGDocument], list[Path]]:
    space = RAGSpace(user_id=owner, name="Retirement proof")
    db.add(space)
    await db.flush()
    documents, paths = [], []
    for name in ("first.txt", "second.txt"):
        path = stored_file_path(owner, space.id, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"original")
        document = RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename=name,
            original_filename=name,
            content_type="text/plain",
            file_size=8,
            status="ready",
            source_type="upload",
        )
        db.add(document)
        documents.append(document)
        paths.append(path)
    await db.commit()
    return space, documents, paths


@pytest.mark.parametrize("single", [False, True])
@pytest.mark.parametrize("outcome", ["rollback", "ack_lost", "success"])
async def test_row_and_retirement_share_the_callers_commit(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    single: bool,
    outcome: Literal["rollback", "ack_lost", "success"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space, documents, paths = await _documents(db, owner)
        identities = tuple(document.id for document in documents)
        service = RAGSpaceService(db)
        if single:
            for identity in identities:
                await service.delete_document(space.id, identity, owner, commit=False)
        else:
            await service.delete_selected_document_rows(space.id, identities, owner)
        assert all(path.exists() for path in paths)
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
                await observer.scalars(select(RAGFileIntent).where(RAGFileIntent.user_id == owner))
            )
            assert len(pending) == (
                0 if outcome == "rollback" else 2
            ), "Every deleted file needs a durable retirement after a process stops"
        await cleanup_retired_files()
        assert all(path.exists() is (outcome == "rollback") for path in paths)


@pytest.mark.parametrize("cancellations", [1, 2])
async def test_cancellation_joins_all_claimed_retirements_and_their_sql_settlement(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    cancellations: int,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space, documents, paths = await _documents(db, owner)
        await RAGSpaceService(db).delete_selected_document_rows(
            space.id, tuple(document.id for document in documents), owner
        )
        await db.commit()
    entered, release = Event(), Event()
    unlink = Path.unlink

    def controlled_unlink(path: Path, missing_ok: bool = False) -> None:
        if path == paths[0]:
            entered.set()
            if not release.wait(10):
                raise TimeoutError("Test did not release physical cleanup")
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", controlled_unlink)
    cleanup = asyncio.create_task(cleanup_retired_files())
    try:
        assert await asyncio.to_thread(entered.wait, 3), "No durable retirement reached cleanup"
        for _ in range(cancellations):
            cleanup.cancel()
            done, _ = await asyncio.wait({cleanup}, timeout=0.02)
            assert not done, "A cancelled owner returned before finishing its file effects"
    finally:
        release.set()
        if not cleanup.done():
            cleanup.cancel()
        try:
            await cleanup
        except asyncio.CancelledError:
            assert cleanup.cancelled()
    assert not any(path.exists() for path in paths)
    async with AsyncSession(async_engine) as db:
        assert not list(
            await db.scalars(select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner))
        )


@pytest.mark.parametrize("outcome", ["success", "commit_failed", "ack_lost", "write_failed"])
async def test_restoration_publishes_whole_bytes_and_preserves_searchable_passages(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    outcome: Literal["success", "commit_failed", "ack_lost", "write_failed"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space, documents, paths = await _documents(db, owner)
        document, original = documents[0], paths[0]
        identity, space_id = document.id, space.id
        chunk = RAGChunk(
            user_id=owner,
            space_id=space_id,
            document_id=identity,
            chunk_index=0,
            content="The retained searchable passage",
            embedding=[0.0] * settings.rag_spaces_embedding_dimensions,
            embedding_model="controlled-restoration-fixture",
        )
        db.add(chunk)
        await db.commit()
        chunk_id = chunk.id
        original.unlink()
        real_commit, calls = db.commit, 0

        async def controlled_commit() -> None:
            nonlocal calls
            calls += 1
            if calls == 1 or outcome not in {"commit_failed", "ack_lost"}:
                await real_commit()
                return
            if outcome == "ack_lost":
                await real_commit()
            raise ConnectionError("Controlled publication failure")

        monkeypatch.setattr(db, "commit", controlled_commit)
        if outcome == "write_failed":
            real_write = drive_ingest._write_stored_file

            def partial_write(path: Path, content: bytes) -> None:
                real_write(path, content[:3])
                assert not original.exists(), "A partial candidate became the canonical original"
                raise OSError("Controlled partial restoration")

            monkeypatch.setattr(drive_ingest, "_write_stored_file", partial_write)
        if outcome == "success":
            await drive_ingest.restore_in_place(
                db, document, b"whole original", user_id=owner, space_id=space_id
            )
        else:
            with pytest.raises(OSError if outcome == "write_failed" else ConnectionError):
                await drive_ingest.restore_in_place(
                    db, document, b"whole original", user_id=owner, space_id=space_id
                )
        await db.rollback()
        await cleanup_retired_files()
        async with AsyncSession(async_engine) as observer:
            restored = await observer.get(RAGDocument, identity)
            assert restored is not None and restored.status == "ready"
            path = stored_file_path(owner, space_id, restored.filename)
            if outcome in {"success", "ack_lost"}:
                assert path.read_bytes() == b"whole original" and restored.file_size == 14
            else:
                assert restored.filename == original.name and not path.exists()
            retained = await observer.get(RAGChunk, chunk_id)
            assert retained is not None and retained.content == "The retained searchable passage"
            assert retained.embedding_model == "controlled-restoration-fixture"
            assert not list(
                await observer.scalars(
                    select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner)
                )
            )
        assert not original.exists()


@pytest.mark.parametrize("committed", [False, True])
async def test_space_cascade_keeps_a_durable_tree_retirement_until_physical_completion(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    committed: bool,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space, _, paths = await _documents(db, owner)
        directory = paths[0].parent
        await RAGSpaceService(db).delete_space(space.id, owner, commit=False)
        assert directory.exists() and all(path.exists() for path in paths)
        if committed:
            await db.commit()
        else:
            await db.rollback()
        async with AsyncSession(async_engine) as observer:
            pending = list(
                await observer.scalars(
                    select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner)
                )
            )
            assert (
                bool(pending) is committed
            ), "The only coordinates of an erased space's tree were lost"
        await cleanup_retired_files()
        assert directory.exists() is not committed


async def test_space_cleanup_waits_for_a_still_owned_candidate_writer(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space, _, paths = await _documents(db, owner)
        directory = paths[0].parent
        ticket = await reserve_file(owner, space.id, "unfinished.txt")
        unfinished = directory / "unfinished.txt"
        unfinished.write_bytes(b"partial")
        await RAGSpaceService(db).delete_space(space.id, owner, commit=False)
        await db.commit()
        await cleanup_retired_files()
        assert unfinished.read_bytes() == b"partial", "An active writer's tree was removed"
        # A joined writer explicitly abandons its candidate; no age predicate may do so.
        await abandon_file(ticket)
        await cleanup_retired_files()
        assert not directory.exists(), "The retired space tree is not resumably cleaned"


@pytest.mark.parametrize("commit_deletion", [False, True])
async def test_space_retirement_serializes_late_candidate_admission(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    commit_deletion: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    space_id = uuid4()
    async with AsyncSession(async_engine) as deletion, AsyncSession(async_engine) as writer:
        retirement = await RAGFileRepository(deletion).retire_space(owner, space_id)

        async def reserve() -> None:
            await RAGFileRepository(writer).reserve(owner, space_id, "late.txt")
            await writer.commit()

        admission = asyncio.create_task(reserve())
        try:
            done, _ = await asyncio.wait({admission}, timeout=0.05)
            assert not done, "Admission crossed an unfinished space retirement"
            if commit_deletion:
                await deletion.commit()
                with pytest.raises(RAGFileOwnershipLost):
                    await asyncio.wait_for(admission, 3)
            else:
                await deletion.rollback()
                await asyncio.wait_for(admission, 3)
            await writer.rollback()
            async with AsyncSession(async_engine) as observer:
                pending = list(
                    await observer.scalars(
                        select(RAGFileIntent).where(RAGFileIntent.user_id == owner)
                    )
                )
                assert len(pending) == 1
                assert (pending[0].id == retirement) is commit_deletion
        finally:
            await deletion.rollback()
            if not admission.done():
                admission.cancel()
            await asyncio.gather(admission, return_exceptions=True)

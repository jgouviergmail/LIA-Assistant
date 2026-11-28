"""Real database/file proofs for candidate publication and exclusive cleanup ownership."""

import uuid
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import drive_ingest
from src.domains.rag_spaces.file_lifecycle import (
    abandon_file,
    cleanup_retired_files,
    observe_file,
    reserve_file,
)
from src.domains.rag_spaces.file_models import RAGFileIntent, RAGFileStatus
from src.domains.rag_spaces.file_repository import RAGFileRepository, RAGFileTicket
from src.domains.rag_spaces.models import RAGDocument, RAGSpace
from src.domains.rag_spaces.service import RAGSpaceService
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.domains.users.models import User
from src.infrastructure.file_transfer import LocalFileRead
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _candidate(owner: UUID, space: UUID, filename: str) -> tuple[RAGFileTicket, Path]:
    ticket = await reserve_file(owner, space, filename)
    path = stored_file_path(owner, space, filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(b"candidate")
    reader = await LocalFileRead.async_open(path)
    try:
        await observe_file(ticket, reader.identity_digest)
    finally:
        await reader.close()
    return ticket, path


@pytest.mark.parametrize("outcome", ["rollback", "unknown_ack", "success"])
async def test_candidate_and_document_have_one_publication_commit(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    outcome: Literal["rollback", "unknown_ack", "success"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Publication proof")
        db.add(space)
        await db.commit()
        # A caller's account fence must not deadlock the independent reservation.
        await db.scalar(select(User.id).where(User.id == owner).with_for_update())
        ticket, path = await _candidate(owner, space.id, "candidate.txt")
        async with AsyncSession(async_engine) as observer:
            assert await observer.get(RAGFileIntent, ticket.id) is not None
        db.add(
            RAGDocument(
                user_id=owner,
                space_id=space.id,
                filename=path.name,
                original_filename="Fixture.txt",
                content_type="text/plain",
                file_size=9,
                status="ready",
            )
        )
        await RAGFileRepository(db).publish(ticket)
        if outcome == "rollback":
            await db.rollback()
        else:
            await db.commit()
        if outcome != "success":
            # The producer cannot distinguish a refused commit from a lost ACK.
            await abandon_file(ticket)
        await cleanup_retired_files()
        assert path.exists() is (outcome != "rollback")
        async with AsyncSession(async_engine) as observer:
            assert await observer.get(RAGFileIntent, ticket.id) is None


async def test_removers_cannot_share_or_steal_a_claim_or_settle_a_new_owner(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    ticket, path = await _candidate(owner, uuid4(), "retired.txt")
    await abandon_file(ticket)
    async with AsyncSession(async_engine) as first, AsyncSession(async_engine) as second:
        old = await RAGFileRepository(first).claim_removal()
        assert old is not None
        assert await RAGFileRepository(second).claim_removal() is None
        await second.rollback()
        await first.commit()
        assert await RAGFileRepository(second).claim_removal() is None
        assert await RAGFileRepository(second).retire_stopped_worker(uuid4()) == 0
        await second.commit()
        assert not await RAGFileRepository(second).settle_removal(
            replace(old, owner_token=uuid4()), removed=True
        )
        assert await RAGFileRepository(second).retire_stopped_worker(old.worker_id) == 1
        await second.commit()
        current = await RAGFileRepository(second).claim_removal()
        assert current is not None and current.owner_token != old.owner_token
        await second.commit()
        assert not await RAGFileRepository(first).settle_removal(old, removed=True)
        await first.commit()
        assert path.read_bytes() == b"candidate"
        assert await RAGFileRepository(second).settle_removal(current, removed=False)
        await second.commit()
    await cleanup_retired_files()
    assert not path.exists()


async def test_failed_unlink_is_retained_and_does_not_starve_other_files(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner, space = await commit_owner(async_engine, committed_user_ids), uuid4()
    first, blocked = await _candidate(owner, space, "blocked.txt")
    second, ready = await _candidate(owner, space, "ready.txt")
    await abandon_file(first)
    await abandon_file(second)
    unlink = Path.unlink
    attempts = 0

    def refuse_once(path: Path, missing_ok: bool = False) -> None:
        nonlocal attempts
        if path == blocked:
            attempts += 1
            if attempts == 1:
                raise PermissionError("Controlled filesystem refusal")
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse_once)
    await cleanup_retired_files()
    assert attempts == 1 and blocked.exists() and not ready.exists()
    async with AsyncSession(async_engine) as db:
        row = await db.get(RAGFileIntent, first.id)
        assert row is not None and row.status == RAGFileStatus.RETIRED
        assert row.owner_token is None
    await cleanup_retired_files()
    assert attempts == 2 and not blocked.exists()


@pytest.mark.parametrize("outcome", ["commit_failed", "unknown_ack", "occupied"])
@pytest.mark.parametrize("producer", ["drive", "upload"])
async def test_failed_source_creation_closes_only_its_own_file_effect(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    outcome: Literal["commit_failed", "unknown_ack", "occupied"],
    producer: Literal["drive", "upload"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Failed creation proof")
        db.add(space)
        await db.commit()
        occupied: Path | None = None
        if outcome == "occupied":
            identity = uuid4()
            occupied = stored_file_path(owner, space.id, f"{identity.hex}.txt")
            occupied.parent.mkdir(parents=True)
            occupied.write_bytes(b"preexisting")
            monkeypatch.setattr(uuid, "uuid4", lambda: identity)
        else:
            real_commit = db.commit

            async def failed_commit() -> None:
                if outcome == "unknown_ack":
                    await real_commit()
                raise ConnectionError("Controlled commit failure")

            monkeypatch.setattr(db, "commit", failed_commit)
        expected_error = FileExistsError if outcome == "occupied" else ConnectionError
        with pytest.raises(expected_error):
            if producer == "drive":
                await drive_ingest.create_pending_document(
                    db,
                    space_id=space.id,
                    user_id=owner,
                    content=b"candidate",
                    extension=".txt",
                    original_name="Fixture.txt",
                    content_type="text/plain",
                    source_fields={"source_type": "drive"},
                )
            else:
                await RAGSpaceService(db).upload_document(
                    space.id, owner, UploadFile(filename="Fixture.txt", file=BytesIO(b"candidate"))
                )
        await db.rollback()
        async with AsyncSession(async_engine) as observer:
            pending = list(
                await observer.scalars(
                    select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner)
                )
            )
            documents = list(
                await observer.scalars(select(RAGDocument).where(RAGDocument.user_id == owner))
            )
        assert pending == [], "Joined failure must not require a future worker-stop attestation"
        if occupied is not None:
            assert occupied.read_bytes() == b"preexisting"
        elif outcome == "commit_failed":
            assert not list(tmp_path.rglob("*.txt"))
        else:
            assert len(documents) == 1
            kept = documents[0]
            assert (
                stored_file_path(owner, kept.space_id, kept.filename).read_bytes() == b"candidate"
            )

"""A projection's source verdict and searchable passages share the same real SQL outcome."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.meetings.index_publication import capture_minutes_publication
from src.domains.meetings.indexing import _prepare_minutes, index_minutes
from src.domains.meetings.models import (
    Meeting,
    MeetingAudioFormat,
    MeetingIndexState,
    MeetingStatus,
)
from src.domains.meetings.repository import MeetingRepository
from src.domains.rag_spaces import processing
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGChunk, RAGDocument
from src.domains.rag_spaces.publication import install_publication
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _create_minutes(engine: AsyncEngine, owner: UUID) -> UUID:
    """Commit the source so independent projection sessions see the actual row."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        meeting = Meeting(
            user_id=owner,
            status=MeetingStatus.READY,
            started_at=datetime.now(UTC),
            audio_format=MeetingAudioFormat.WEBM_OPUS,
            client_timezone="UTC",
            report_current={"title": "Atomic minutes", "participants": [], "sections": []},
        )
        db.add(meeting)
        await db.commit()
        return meeting.id


@pytest.mark.parametrize("outcome", ["success", "refused", "ack_lost"])
async def test_minutes_verdict_and_passages_have_one_publication_outcome(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    outcome: Literal["success", "refused", "ack_lost"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    install_publication("meeting", capture_minutes_publication)
    owner = await commit_owner(async_engine, committed_user_ids)
    meeting_id = await _create_minutes(async_engine, owner)

    fault_injected = False

    class PublicationSession(AsyncSession):
        async def commit(self) -> None:
            nonlocal fault_injected
            publishing = any(
                isinstance(row, RAGDocument) and row.status == "ready"
                for row in self.identity_map.values()
            )
            inject = publishing and outcome != "success" and not fault_injected
            if inject:
                fault_injected = True
                if outcome == "refused":
                    raise OSError("Controlled publication commit refusal")
            await super().commit()
            if inject:
                raise OSError("Controlled loss of committed acknowledgement")

    @asynccontextmanager
    async def processing_session() -> AsyncIterator[AsyncSession]:
        async with PublicationSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    calls = 0

    class Embeddings:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            nonlocal calls
            calls += 1
            return [[0.1] * self.output_dimensionality for _ in texts]

    monkeypatch.setattr(processing, "get_db_context", processing_session)
    monkeypatch.setattr(processing, "get_rag_embeddings", Embeddings)
    assert await index_minutes(meeting_id) is (outcome == "success")
    assert calls == 1
    assert fault_injected is (outcome != "success")
    async with AsyncSession(async_engine) as db:
        current = await db.get(Meeting, meeting_id)
        assert current is not None and current.rag_document_id is not None
        document = await db.get(RAGDocument, current.rag_document_id)
        assert document is not None
        passages = list(
            await db.scalars(select(RAGChunk.content).where(RAGChunk.document_id == document.id))
        )
        path = stored_file_path(owner, document.space_id, document.filename)
        assert b"Atomic minutes" in path.read_bytes()
        published = outcome != "refused"
        assert (document.status == "ready") is published
        assert bool(passages) is published
        assert current.index_state == (
            MeetingIndexState.INDEXED if published else MeetingIndexState.ERROR
        )
        indexed_at = current.indexed_at
        late = await capture_minutes_publication(document.id, owner, document.space_id, path)
    # A late failure of the same rendering must not undo an acknowledged newer verdict.
    await late.failed()
    async with AsyncSession(async_engine) as db:
        current = await db.get(Meeting, meeting_id)
        assert current is not None and current.indexed_at == indexed_at
        assert current.index_state == (
            MeetingIndexState.INDEXED if published else MeetingIndexState.ERROR
        )


async def test_reindex_minutes_without_original_keeps_their_source_and_searchable_passages(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    install_publication("meeting", capture_minutes_publication)
    owner = await commit_owner(async_engine, committed_user_ids)
    meeting_id = await _create_minutes(async_engine, owner)

    class Embeddings:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            return [[0.1] * self.output_dimensionality for _ in texts]

    monkeypatch.setattr(processing, "get_rag_embeddings", Embeddings)
    assert await index_minutes(meeting_id)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        meeting = await db.get(Meeting, meeting_id)
        assert meeting is not None and meeting.rag_document_id is not None
        document = await db.get(RAGDocument, meeting.rag_document_id)
        assert document is not None
        original = stored_file_path(owner, document.space_id, document.filename)
        original.unlink()
        assert await RAGJobsRepository(db).requeue_documents_for_reindex([document.id]) == 1
        await db.commit()
    assert await processing.process_document(
        document_id=document.id,
        space_id=document.space_id,
        user_id=owner,
        filename=document.filename,
        original_filename=document.original_filename,
        content_type=document.content_type,
    )
    async with AsyncSession(async_engine) as db:
        current = await db.get(Meeting, meeting_id)
        row = await db.get(RAGDocument, document.id)
        assert current is not None and current.index_state == MeetingIndexState.INDEXED
        assert row is not None and row.status == "ready"
        passages = list(
            await db.scalars(select(RAGChunk.content).where(RAGChunk.document_id == document.id))
        )
        assert "Atomic minutes" in "\n".join(passages)


async def test_missing_staged_revision_keeps_the_last_serving_original(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    install_publication("meeting", capture_minutes_publication)
    owner = await commit_owner(async_engine, committed_user_ids)
    meeting_id = await _create_minutes(async_engine, owner)
    calls = 0

    class Embeddings:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            nonlocal calls
            calls += 1
            return [[0.1] * self.output_dimensionality for _ in texts]

    monkeypatch.setattr(processing, "get_rag_embeddings", Embeddings)
    assert await index_minutes(meeting_id)
    async with AsyncSession(async_engine) as db:
        meeting = await db.get(Meeting, meeting_id)
        assert meeting is not None and meeting.rag_document_id is not None
        document = await db.get(RAGDocument, meeting.rag_document_id)
        assert document is not None
        document_id = document.id
        original = stored_file_path(owner, document.space_id, document.filename)
        original_bytes = original.read_bytes()
        await MeetingRepository(db).set_report_current(
            meeting_id,
            report={"title": "Next minutes", "participants": [], "sections": []},
            edited_at=datetime.now(UTC),
            location_label=None,
            touch_location=False,
        )
    candidate = await _prepare_minutes(meeting_id)
    assert candidate is not None and "replacement" in candidate
    stored_file_path(owner, candidate["space_id"], candidate["filename"]).unlink()
    assert await processing.process_document(**candidate) is False
    assert calls == 1, "A missing revision must be refused before paid embedding"
    assert original.read_bytes() == original_bytes
    async with AsyncSession(async_engine) as db:
        document = await db.get(RAGDocument, document_id)
        assert document is not None and document.status == "ready"
        assert document.filename == original.name
        passages = list(
            await db.scalars(select(RAGChunk.content).where(RAGChunk.document_id == document_id))
        )
        assert "Atomic minutes" in "\n".join(passages)

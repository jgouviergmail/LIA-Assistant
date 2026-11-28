"""A first projection releases a stopped worker and late errors cannot undo a newer result."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.meetings.index_publication import capture_minutes_publication
from src.domains.meetings.index_recovery import recover_pending_indexes
from src.domains.meetings.index_repository import MeetingIndexRepository
from src.domains.meetings.indexing import index_minutes
from src.domains.meetings.models import (
    Meeting,
    MeetingAudioFormat,
    MeetingIndexState,
    MeetingStatus,
)
from src.domains.meetings.repository import MeetingRepository
from src.domains.rag_spaces import processing
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGDocument
from src.domains.rag_spaces.publication import install_publication
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("multiple_batches", [False, True])
async def test_first_projection_edit_releases_its_finished_worker_for_recovery(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    multiple_batches: bool,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    if multiple_batches:
        monkeypatch.setattr(processing, "EMBEDDING_BATCH_SIZE", 1)
        monkeypatch.setattr(settings, "rag_spaces_chunk_size", 120)
        monkeypatch.setattr(settings, "rag_spaces_chunk_overlap", 20)
    install_publication("meeting", capture_minutes_publication)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        meeting = Meeting(
            user_id=owner,
            status=MeetingStatus.READY,
            started_at=datetime.now(UTC),
            audio_format=MeetingAudioFormat.WEBM_OPUS,
            client_timezone="UTC",
            report_current={
                "title": "Initial minutes",
                "participants": [],
                "sections": (
                    [
                        {
                            "key": "notes",
                            "label": "Notes",
                            "kind": "paragraph",
                            "paragraph": "A documented observation. " * 100,
                        }
                    ]
                    if multiple_batches
                    else []
                ),
            },
            index_state=MeetingIndexState.PENDING,
        )
        db.add(meeting)
        await db.commit()
        meeting_id, initial_updated_at = meeting.id, meeting.updated_at

    calls = 0

    class Embeddings:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            nonlocal calls
            calls += 1
            if calls == 1:
                async with AsyncSession(async_engine) as db:
                    await MeetingRepository(db).set_report_current(
                        meeting_id,
                        report={"title": "Current minutes", "participants": [], "sections": []},
                        edited_at=datetime.now(UTC),
                        location_label=None,
                        touch_location=False,
                    )
            return [[0.1] * self.output_dimensionality for _ in texts]

    monkeypatch.setattr(processing, "get_rag_embeddings", Embeddings)
    assert await index_minutes(meeting_id) is False
    assert calls == 1, "An obsolete candidate spent another embedding batch after the source edit"
    async with AsyncSession(async_engine) as db:
        current = await db.get(Meeting, meeting_id)
        assert current is not None and current.rag_document_id is not None
        document = await db.get(RAGDocument, current.rag_document_id)
        assert document is not None
        assert document.worker_id is None, "The finished worker still holds its initial projection"
        await db.execute(
            update(Meeting)
            .where(Meeting.id == meeting_id)
            .values(
                updated_at=datetime.now(UTC)
                - timedelta(seconds=settings.meetings_reaper_interval_seconds * 2)
            )
        )
        await db.commit()
    await recover_pending_indexes(limit=1, grace_seconds=settings.meetings_reaper_interval_seconds)
    async with AsyncSession(async_engine) as db:
        current = await db.get(Meeting, meeting_id)
        assert current is not None and current.rag_document_id is not None
        assert current.index_state == MeetingIndexState.INDEXED
        document = await db.get(RAGDocument, current.rag_document_id)
        assert document is not None and document.status == "ready"
        assert (
            b"Current minutes"
            in stored_file_path(owner, document.space_id, document.filename).read_bytes()
        )
        indexed_at, document_id = current.indexed_at, current.rag_document_id
        await MeetingIndexRepository(db).set_state(
            meeting_id,
            state=MeetingIndexState.ERROR,
            rag_document_id=None,
            indexed_at=None,
            expected_updated_at=initial_updated_at,
        )
        await db.refresh(current)
        assert (current.index_state, current.rag_document_id, current.indexed_at) == (
            MeetingIndexState.INDEXED,
            document_id,
            indexed_at,
        )

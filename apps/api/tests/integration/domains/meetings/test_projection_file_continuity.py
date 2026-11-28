"""A meeting revision keeps the searchable original until complete replacement publication."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.meetings.index_publication import capture_minutes_publication
from src.domains.meetings.indexing import index_minutes
from src.domains.meetings.models import Meeting, MeetingAudioFormat, MeetingStatus
from src.domains.meetings.reapers import meetings_job_reaper
from src.domains.meetings.repository import MeetingRepository
from src.domains.rag_spaces import processing
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGSpace
from src.domains.rag_spaces.publication import install_publication
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("provider_fails", "change"),
    [
        (False, None),
        (True, None),
        (False, "report"),
        (False, "location"),
        (False, "language"),
        (False, "inactive"),
    ],
)
async def test_meeting_reindex_keeps_its_original_and_passages_until_validated(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    provider_fails: bool,
    change: Literal["report", "location", "language", "inactive"] | None,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    install_publication("meeting", capture_minutes_publication)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Meetings", kind="meetings")
        db.add(space)
        await db.flush()
        document = RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename="serving.md",
            original_filename="Minutes.md",
            file_size=3,
            content_type="text/markdown",
            status="ready",
            source_type="meeting",
            chunk_count=1,
            embedding_model=settings.rag_spaces_embedding_model,
        )
        db.add(document)
        await db.flush()
        db.add(
            RAGChunk(
                user_id=owner,
                space_id=space.id,
                document_id=document.id,
                chunk_index=0,
                content="old",
                embedding=[0.1] * settings.rag_spaces_embedding_dimensions,
                embedding_model=settings.rag_spaces_embedding_model,
            )
        )
        meeting = Meeting(
            user_id=owner,
            status=MeetingStatus.READY,
            started_at=datetime.now(UTC),
            audio_format=MeetingAudioFormat.WEBM_OPUS,
            client_timezone="UTC",
            report_current={"title": "Changed minutes", "participants": [], "sections": []},
            rag_document_id=document.id,
        )
        db.add(meeting)
        await db.commit()
        document_id, meeting_id = document.id, meeting.id
        path = stored_file_path(owner, space.id, document.filename)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"old")

    seen: list[tuple[str, bytes, list[str]]] = []
    edited = False

    class Embeddings:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            nonlocal edited
            async with AsyncSession(async_engine) as observer:
                row = await observer.get(RAGDocument, document_id)
                assert row is not None
                passages = list(
                    await observer.scalars(
                        select(RAGChunk.content).where(RAGChunk.document_id == document_id)
                    )
                )
                seen.append((row.status, path.read_bytes(), passages))
                if change is not None and not edited:
                    edited = True
                    if change in {"report", "location"}:
                        await MeetingRepository(observer).set_report_current(
                            meeting_id,
                            report={
                                "title": (
                                    "Latest minutes" if change == "report" else "Changed minutes"
                                ),
                                "participants": [],
                                "sections": [],
                            },
                            edited_at=datetime.now(UTC),
                            location_label="New room" if change == "location" else None,
                            touch_location=change == "location",
                        )
                    else:
                        values = (
                            {"language": "en"} if change == "language" else {"is_active": False}
                        )
                        await observer.execute(
                            update(User).where(User.id == owner).values(**values)
                        )
                        await observer.commit()
            if provider_fails:
                raise OSError("Controlled embedding refusal")
            return [[0.1] * self.output_dimensionality for _ in texts]

    monkeypatch.setattr(processing, "get_rag_embeddings", Embeddings)
    indexed = await index_minutes(meeting_id)
    if change is None:
        assert indexed is not provider_fails
    else:
        assert indexed is False
    assert seen and all(snapshot == ("ready", b"old", ["old"]) for snapshot in seen)
    async with AsyncSession(async_engine) as observer:
        row = await observer.get(RAGDocument, document_id)
        assert row is not None and row.status == "ready"
        current = stored_file_path(owner, row.space_id, row.filename)
        if provider_fails or change is not None:
            assert current == path and current.read_bytes() == b"old"
        else:
            assert current != path and b"Changed minutes" in current.read_bytes()
            assert not path.exists()

    if change is not None and change != "inactive":
        async with AsyncSession(async_engine) as db:
            await db.execute(
                update(Meeting)
                .where(Meeting.id == meeting_id)
                .values(
                    updated_at=datetime.now(UTC)
                    - timedelta(seconds=settings.meetings_reaper_interval_seconds * 2)
                )
            )
            await db.commit()
        await meetings_job_reaper()
        async with AsyncSession(async_engine) as db:
            row = await db.get(RAGDocument, document_id)
            recovered_meeting = await db.get(Meeting, meeting_id)
            assert row is not None and recovered_meeting is not None
            expected = {
                "report": b"Latest minutes",
                "location": b"New room",
                "language": b"Meeting minutes",
            }[change]
            assert expected in stored_file_path(owner, row.space_id, row.filename).read_bytes()
            assert recovered_meeting.index_state is not None
            assert recovered_meeting.index_state.value == "indexed"

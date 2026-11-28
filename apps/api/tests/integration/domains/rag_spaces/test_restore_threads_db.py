"""A lost Gmail original comes back, on real PostgreSQL and a real disk (ADR-395 §7).

What only the database and the disk prove:

- an UNCHANGED thread whose rendering was erased gets a completely written original
  on the same row, its passages untouched, nothing embedded again;
- a thread that CHANGED meanwhile keeps its document identity; its new original
  and passages replace the previous generation together once indexing succeeds;
- either way the label source is released — COMPLETED, its lease cleared, its count
  read, its history anchor untouched. The lease is taken as the restoration takes it
  (raw SQL) and the pass loads the source in a session of its own.

The account-file fence and the pipeline open connections of their own, so the
fixtures are committed for real (``committed_account_session``) and removed after.
Gmail itself is not exercised (a double answers the thread); embedding is mocked.
"""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import mail_sync, processing
from src.domains.rag_spaces.generations import EmbeddingGeneration, configured_generation
from src.domains.rag_spaces.mail_source_service import RAGMailSyncService
from src.domains.rag_spaces.models import (
    RAGDocument,
    RAGDocumentSourceType,
    RAGDocumentStatus,
    RAGMailSource,
    RAGSourceSyncStatus,
    RAGSpace,
)
from src.domains.rag_spaces.source_worker_lease import background_source_lease, source_worker_scope
from tests.fixtures.factories import UserFactory
from tests.helpers.committed_account_session import async_session as _committed_session

pytestmark = pytest.mark.integration
committed_account_session = _committed_session

LABEL = "Label_42"
ANCHOR = 100
#: The newest message of the thread the double answers.
NEWEST_MS = 1_780_000_000_000
NEWEST = datetime.fromtimestamp(NEWEST_MS / 1000, tz=UTC)


def _b64(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii")


def _thread(thread_id: str) -> dict[str, Any]:
    """A thread ``render_thread`` reads: one plain-text message carrying the label."""
    headers = [
        {"name": "From", "value": "lab@example.com"},
        {"name": "To", "value": "owner@example.com"},
        {"name": "Subject", "value": "Blood test results"},
    ]
    return {
        "id": thread_id,
        "historyId": "900",
        "messages": [
            {
                "id": "m1",
                "threadId": thread_id,
                "internalDate": str(NEWEST_MS),
                "labelIds": [LABEL, "INBOX"],
                "payload": {
                    "mimeType": "multipart/mixed",
                    "headers": headers,
                    "parts": [
                        {
                            "mimeType": "text/plain",
                            "body": {"data": _b64("Your results are attached. All normal.")},
                        }
                    ],
                },
            }
        ],
    }


class _GmailDouble:
    """The one call the targeted pass makes, answered from memory."""

    def __init__(self, threads: dict[str, dict[str, Any]]) -> None:
        self.threads = threads
        self.read: list[str] = []
        self.closed = False

    async def get_thread(self, thread_id: str, **_: Any) -> dict[str, Any]:
        self.read.append(thread_id)
        return self.threads[thread_id]

    async def close(self) -> None:
        self.closed = True


class _FakeEmbeddings:
    def __init__(self, generation: EmbeddingGeneration | None = None) -> None:
        target = generation or configured_generation()
        self.model_name = target.model.removeprefix("models/")
        self.output_dimensionality = target.dimensions
        self.calls = 0

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[0.001] * self.output_dimensionality for _ in texts]


@pytest.fixture
def embeddings() -> _FakeEmbeddings:
    return _FakeEmbeddings()


@pytest.fixture
def storage(
    committed_account_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    embeddings: _FakeEmbeddings,
) -> Path:
    """The pass and the pipeline on the committed session, the storage root a temp dir."""
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_mail_sync_enabled", True)

    @asynccontextmanager
    async def _session() -> AsyncIterator[AsyncSession]:
        yield committed_account_session

    @asynccontextmanager
    async def _unrecorded(*, user_id: object, section: str) -> AsyncIterator[None]:
        yield

    monkeypatch.setattr(mail_sync, "get_db_context", _session)
    monkeypatch.setattr(processing, "get_db_context", _session)
    monkeypatch.setattr(processing, "get_rag_embeddings", lambda generation: embeddings)
    monkeypatch.setattr(mail_sync, "space_read", _unrecorded)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    return tmp_path


async def _seed(db: AsyncSession, *, stamp: datetime) -> tuple[UUID, UUID, UUID, UUID, str]:
    """A label source and one READY thread document whose stored rendering is gone."""
    owner = UserFactory.create()
    db.add(owner)
    await db.flush()
    space = RAGSpace(name="Mail", user_id=owner.id, is_active=True)
    db.add(space)
    await db.flush()
    source = RAGMailSource(
        space_id=space.id,
        user_id=owner.id,
        label_id=LABEL,
        label_name="Health",
        sync_status=RAGSourceSyncStatus.COMPLETED,
        last_history_id=ANCHOR,
    )
    db.add(source)
    await db.flush()
    lost = RAGDocument(
        space_id=space.id,
        user_id=owner.id,
        filename="erased-with-the-container.md",
        original_filename="Blood test results.md",
        file_size=64,
        content_type="text/markdown",
        status=RAGDocumentStatus.READY,
        source_type=RAGDocumentSourceType.MAIL,
        mail_source_id=source.id,
        mail_thread_id="t-old",
        mail_last_message_at=stamp,
    )
    db.add(lost)
    await db.commit()
    return owner.id, space.id, source.id, lost.id, lost.filename


async def _restore(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, owner: UUID, source: UUID
) -> _GmailDouble:
    client = _GmailDouble({"t-old": _thread("t-old")})
    monkeypatch.setattr(mail_sync, "gmail_client_or_none", AsyncMock(return_value=client))
    # The restoration takes the lease as the « Synchronise » button does; the
    # pass then loads the source afresh, in a session of its own.
    row = await db.get(RAGMailSource, source)
    assert row is not None
    lease = background_source_lease("mail", source, row.space_id, owner)
    assert await RAGMailSyncService(db).try_acquire_sync_lock(source, worker_id=lease.worker_id)
    db.expire_all()
    with source_worker_scope(lease):
        assert await mail_sync.restore_threads(source, owner, ("t-old",)) is True
    assert client.read == ["t-old"]
    assert client.closed is True
    return client


async def _released(db: AsyncSession, source: UUID) -> tuple[Any, ...]:
    row = (
        await db.execute(
            text(
                "SELECT sync_status, lease_expires_at, worker_id, last_history_id, "
                "synced_thread_count FROM rag_mail_sources WHERE id = :id"
            ),
            {"id": str(source)},
        )
    ).one()
    return tuple(row)


async def test_an_unchanged_thread_gets_its_rendering_back_in_place(
    committed_account_session: AsyncSession,
    storage: Path,
    monkeypatch: pytest.MonkeyPatch,
    embeddings: _FakeEmbeddings,
) -> None:
    db = committed_account_session
    owner, space, source, lost_id, filename = await _seed(db, stamp=NEWEST)

    await _restore(db, monkeypatch, owner, source)

    documents = (
        await db.scalars(select(RAGDocument).where(RAGDocument.mail_source_id == source))
    ).all()
    assert [document.id for document in documents] == [lost_id]  # the same row
    assert documents[0].status == RAGDocumentStatus.READY
    original = storage / str(owner) / str(space) / documents[0].filename
    assert not (storage / str(owner) / str(space) / filename).exists()
    assert "All normal." in original.read_text(encoding="utf-8")
    assert documents[0].file_size == original.stat().st_size
    assert embeddings.calls == 0  # its passages were never touched
    assert await _released(db, source) == (RAGSourceSyncStatus.COMPLETED, None, None, ANCHOR, 1)


async def test_a_thread_that_changed_is_rendered_anew_before_its_old_document_goes(
    committed_account_session: AsyncSession,
    storage: Path,
    monkeypatch: pytest.MonkeyPatch,
    embeddings: _FakeEmbeddings,
) -> None:
    db = committed_account_session
    owner, space, source, lost_id, _filename = await _seed(
        db, stamp=datetime(2026, 1, 1, tzinfo=UTC)  # older than the newest message
    )

    await _restore(db, monkeypatch, owner, source)

    documents = (
        await db.scalars(select(RAGDocument).where(RAGDocument.mail_source_id == source))
    ).all()
    assert len(documents) == 1
    rendered = documents[0]
    assert rendered.id == lost_id
    assert rendered.filename != _filename
    assert rendered.status == RAGDocumentStatus.READY
    assert rendered.mail_last_message_at == NEWEST
    original = storage / str(owner) / str(space) / rendered.filename
    assert "All normal." in original.read_text(encoding="utf-8")
    assert embeddings.calls >= 1
    assert await _released(db, source) == (RAGSourceSyncStatus.COMPLETED, None, None, ANCHOR, 1)

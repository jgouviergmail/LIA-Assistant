"""Re-reading the native PDFs already indexed, so their ruled tables become rows.

ADR-400 amendment 2026-12-21: a document indexed before the table reading keeps its
old passages until it is read again. The tool selects exactly the native PDFs whose
reading changes (a READY document, no page read by OCR, its original on disk, a page
whose table reading differs from its plain layer), reports counts, and with ``--apply``
puts them back in the durable queue: the reaper re-reads each, its passages swapped
atomically. Nothing paid is called to select.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from scripts.rag import reread_pdf_tables
from src.core.config import settings
from src.domains.rag_spaces import processing
from src.domains.rag_spaces.generations import EmbeddingGeneration, configured_generation
from src.domains.rag_spaces.models import (
    RAGChunk,
    RAGDocument,
    RAGDocumentSourceType,
    RAGDocumentStatus,
    RAGSpace,
)
from tests.helpers.committed_users import commit_owner
from tests.helpers.pdf_tables import draw_ruled_table

pytestmark = pytest.mark.integration

PDF = "application/pdf"


def _pdf(*, table: bool, scanned_page: bool = False) -> bytes:
    """A one-page PDF, with a ruled table or a sentence; and a picture-only page after it."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 60), "Quarterly invoice summary", fontsize=12)
    if table:
        draw_ruled_table(page)
    else:
        page.insert_text((72, 90), "No table on this page, only a sentence.", fontsize=10)
    if scanned_page:
        picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
        picture.clear_with(200)
        scan = doc.new_page()
        scan.insert_image(scan.rect, pixmap=picture)
    data = bytes(doc.tobytes())
    doc.close()
    return data


@dataclass(frozen=True)
class Seeded:
    """The seeded documents, by what the selection must decide of each."""

    table: uuid.UUID
    plain: uuid.UUID
    ocr: uuid.UUID
    no_original: uuid.UUID
    mail: uuid.UUID
    in_error: uuid.UUID
    corrupt: uuid.UUID
    unread_scan: uuid.UUID


@pytest.fixture
def storage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    yield tmp_path


@pytest.fixture
async def seeded(
    async_engine: AsyncEngine, committed_user_ids: list[uuid.UUID], storage: Path
) -> AsyncIterator[Seeded]:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name=f"Invoices {uuid.uuid4().hex[:6]}")
        db.add(space)
        await db.flush()
        folder = storage / str(owner) / str(space.id)
        folder.mkdir(parents=True)

        def document(
            name: str,
            *,
            content: bytes | None,
            content_type: str = PDF,
            status: str = RAGDocumentStatus.READY,
            ocr_pages: int = 0,
            source_type: str = RAGDocumentSourceType.UPLOAD,
        ) -> RAGDocument:
            if content is not None:
                (folder / name).write_bytes(content)
            row = RAGDocument(
                id=uuid.uuid4(),
                user_id=owner,
                space_id=space.id,
                filename=name,
                original_filename=name,
                file_size=len(content or b""),
                content_type=content_type,
                status=status,
                ocr_pages=ocr_pages,
                source_type=source_type,
                chunk_count=1,
                embedding_model=configured_generation().model,
            )
            db.add(row)
            return row

        rows = Seeded(
            table=document("table.pdf", content=_pdf(table=True)).id,
            plain=document("plain.pdf", content=_pdf(table=False)).id,
            ocr=document("scan.pdf", content=_pdf(table=True), ocr_pages=1).id,
            no_original=document("gone.pdf", content=None).id,
            mail=document(
                "thread.md",
                content=b"# A thread\n\n## 2026-03-01T08:00+00:00 Ana\n\nHello.",
                content_type="text/markdown",
                source_type=RAGDocumentSourceType.MAIL,
            ).id,
            in_error=document(
                "failed.pdf", content=_pdf(table=True), status=RAGDocumentStatus.ERROR
            ).id,
            corrupt=document("corrupt.pdf", content=b"%PDF-1.7 not a document").id,
            unread_scan=document("unread-scan.pdf", content=_pdf(table=True, scanned_page=True)).id,
        )
        await db.flush()
        await db.commit()
    yield rows


async def _statuses(engine: AsyncEngine) -> dict[uuid.UUID, str]:
    async with AsyncSession(engine) as db:
        rows = await db.execute(select(RAGDocument.id, RAGDocument.status))
        return dict(rows.tuples().all())


async def test_only_native_pdfs_whose_reading_changes_are_selected(seeded: Seeded) -> None:
    report = await reread_pdf_tables.run(apply=False)

    assert report.selected == (seeded.table,)
    assert (report.examined, report.missing, report.unreadable) == (5, 1, 1)
    assert (report.with_scans, report.already_read) == (1, 0)
    assert report.table_pages == 1
    assert report.estimated_tokens > 0


async def test_without_apply_nothing_changes(async_engine: AsyncEngine, seeded: Seeded) -> None:
    before = await _statuses(async_engine)

    report = await reread_pdf_tables.run(apply=False)

    assert report.requeued == 0
    assert await _statuses(async_engine) == before


async def test_apply_requeues_exactly_the_selection(
    async_engine: AsyncEngine, seeded: Seeded
) -> None:
    before = await _statuses(async_engine)

    report = await reread_pdf_tables.run(apply=True)

    after = await _statuses(async_engine)
    assert report.requeued == 1
    assert after[seeded.table] == RAGDocumentStatus.PENDING
    assert {k: v for k, v in after.items() if k != seeded.table} == {
        k: v for k, v in before.items() if k != seeded.table
    }


class _FakeEmbeddings:
    def __init__(self, generation: EmbeddingGeneration | None = None) -> None:
        target = generation or configured_generation()
        self.model_name = target.model.removeprefix("models/")
        self.output_dimensionality = target.dimensions

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.001] * self.output_dimensionality for _ in texts]


async def test_a_requeued_document_is_read_again_with_its_tables(
    async_engine: AsyncEngine, seeded: Seeded, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Put back in the queue, it is read again by the processing door: its rows come in.

    (That its old passages serve until the atomic swap is the processing door's own
    contract, proved by ``test_processing_durable.py`` and ``test_reindex_*``.)
    """
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        document = await db.get(RAGDocument, seeded.table)
        assert document is not None
        db.add(
            RAGChunk(
                document_id=document.id,
                space_id=document.space_id,
                user_id=document.user_id,
                chunk_index=0,
                content="Item Qty Price Widget 4 12.50",
                embedding=[0.001] * configured_generation().dimensions,
                embedding_model=configured_generation().model,
            )
        )
        await db.commit()
        fields = (document.id, document.space_id, document.user_id, document.filename)

    await reread_pdf_tables.run(apply=True)

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    monkeypatch.setattr(processing, "get_db_context", session)
    monkeypatch.setattr(processing, "get_rag_embeddings", _FakeEmbeddings)
    identity, space_id, user_id, filename = fields
    assert user_id is not None
    assert await processing.process_document(
        document_id=identity,
        space_id=space_id,
        user_id=user_id,
        filename=filename,
        original_filename=filename,
        content_type=PDF,
    )

    async with AsyncSession(async_engine) as db:
        status = await db.scalar(select(RAGDocument.status).where(RAGDocument.id == identity))
        contents = (
            await db.scalars(
                text("SELECT content FROM rag_chunks WHERE document_id = :id"), {"id": identity}
            )
        ).all()
    assert status == RAGDocumentStatus.READY
    assert any("| Widget | 4 | 12.50 |" in content for content in contents)
    again = await reread_pdf_tables.run(apply=False)
    assert again.selected == () and again.already_read == 1

"""Re-read the native PDFs already indexed, so their ruled tables become rows.

ADR-400 amendments 2026-12-21 and 2026-12-25. A PDF indexed before the table reading
(``document_ocr/page_tables.py``), or before a change of it, keeps its old passages, one
cell per line, until it is read again: this is to be played after each of them. The tool
selects exactly the documents that gain: a READY PDF of an account,
its original on disk, NATIVE (no page read by OCR, and no page the door would send to
OCR: re-reading one would pay a transcription the estimate does not hold), at least one
page whose table reading differs from its plain text layer, and stored passages that
differ from the ones the processing would store today — so a second run selects nothing
already re-read. Selecting reads files and passages only, calls nothing paid, and reports
counts, never a name. With ``--apply`` the selection goes back to the durable queue
(``RAGJobsRepository.requeue_documents_for_reindex``): the reaper re-reads each document
through the processing door, its passages swapped atomically, its embedding billed to its
owner as any reindex.

Usage, inside the API container, from its application directory:

    python -m scripts.rag.reread_pdf_tables           # the report alone
    python -m scripts.rag.reread_pdf_tables --apply   # then put the selection back in queue
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import structlog
from sqlalchemy import select

from src.core.config import settings
from src.core.text_decoding import storable_text
from src.domains.document_ocr.pages import pdf_pages
from src.domains.rag_spaces.document_access import document_file_path
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus
from src.domains.rag_spaces.processing import split_into_passages
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.gemini_embeddings import billed_embedding_usage

logger = structlog.get_logger(__name__)

PDF_CONTENT_TYPE = "application/pdf"


@dataclass(frozen=True, slots=True)
class RereadReport:
    """What a pass found and did, in counts.

    Attributes:
        examined: READY PDFs of an account with no page read by OCR, looked at.
        missing: Of those, the originals absent from the storage.
        unreadable: Of those, the files PyMuPDF could not open.
        with_scans: Of those, the PDFs holding a page the door would send to OCR.
        already_read: Of those, the PDFs with tables whose passages are already today's.
        selected: The documents to re-read, in identifier order.
        table_pages: Their pages whose table reading differs from the plain layer.
        current_passages: The passages they hold today.
        estimated_tokens: The embedding tokens their re-reading sends.
        estimated_cost_eur: Their cost at the tariff in base (0.0 when none is cached).
        requeued: The documents put back in the queue (0 without ``--apply``).
    """

    examined: int
    missing: int
    unreadable: int
    with_scans: int
    already_read: int
    selected: tuple[UUID, ...]
    table_pages: int
    current_passages: int
    estimated_tokens: int
    estimated_cost_eur: float
    requeued: int


@dataclass(frozen=True, slots=True)
class _Reading:
    """A stored PDF as the processing door reads it today."""

    scanned: bool
    table_pages: int
    passages: list[str]


def _read_file(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _reading(data: bytes) -> _Reading:
    """The passages the processing would store for this PDF, and its pages read as tables."""
    import pymupdf

    pages = pdf_pages(data)
    if any(page.needs_ocr for page in pages):
        return _Reading(scanned=True, table_pages=0, passages=[])
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        changed = sum(
            1
            for page, read in zip(doc, pages, strict=True)
            if read.text != storable_text(page.get_text())
        )
    # The door's own join of a native PDF's pages (``document_reading._plain``); the
    # integration test runs the processing then this tool, and holds the two equal.
    text = "\n".join(page.text for page in pages)
    return _Reading(scanned=False, table_pages=changed, passages=split_into_passages(text))


async def _candidates() -> list[RAGDocument]:
    async with get_db_context() as db:
        rows = await db.scalars(
            select(RAGDocument)
            .where(
                RAGDocument.content_type == PDF_CONTENT_TYPE,
                RAGDocument.status == RAGDocumentStatus.READY,
                RAGDocument.ocr_pages == 0,
                RAGDocument.user_id.is_not(None),
            )
            .order_by(RAGDocument.id)
        )
        return list(rows.all())


async def _stored_passages(document: RAGDocument) -> list[str]:
    """One short session per document with a table: no session waits on a file read."""
    async with get_db_context() as db:
        return await RAGChunkRepository(db).passages_of(document.id, document.embedding_model)


async def _requeue(selected: list[UUID]) -> int:
    async with get_db_context() as db:
        return await RAGJobsRepository(db).requeue_documents_for_reindex(
            selected, include_errors=False
        )


async def run(*, apply: bool) -> RereadReport:
    """Select the native PDFs whose passages the table reading changes; requeue on demand.

    Args:
        apply: Put the selection back in the durable queue.

    Returns:
        The pass's counts.
    """
    documents = await _candidates()
    selected: list[UUID] = []
    missing = unreadable = with_scans = already_read = 0
    table_pages = current_passages = tokens = 0
    cost = 0.0
    for document in documents:
        try:
            path = document_file_path(document)
        except RuntimeError:
            missing += 1
            continue
        data = await asyncio.to_thread(_read_file, path)
        if data is None:
            missing += 1
            continue
        try:
            reading = await asyncio.to_thread(_reading, data)
        except Exception as error:  # a corrupt file is counted, never a stop
            logger.warning("rag_pdf_table_reread_unreadable", error_type=type(error).__name__)
            unreadable += 1
            continue
        if reading.scanned:
            with_scans += 1
            continue
        if not reading.table_pages:
            continue
        stored = await _stored_passages(document)
        if stored == reading.passages:
            already_read += 1
            continue
        selected.append(document.id)
        table_pages += reading.table_pages
        current_passages += len(stored)
        model = document.embedding_model or settings.rag_spaces_embedding_model
        document_tokens, document_cost = billed_embedding_usage(
            model.removeprefix("models/"), reading.passages
        )
        tokens += document_tokens
        cost += document_cost
    report = RereadReport(
        examined=len(documents),
        missing=missing,
        unreadable=unreadable,
        with_scans=with_scans,
        already_read=already_read,
        selected=tuple(selected),
        table_pages=table_pages,
        current_passages=current_passages,
        estimated_tokens=tokens,
        estimated_cost_eur=round(cost, 6),
        requeued=await _requeue(selected) if apply and selected else 0,
    )
    logger.info(
        "rag_pdf_table_reread",
        examined=report.examined,
        missing=report.missing,
        unreadable=report.unreadable,
        with_scans=report.with_scans,
        already_read=report.already_read,
        selected=len(report.selected),
        table_pages=report.table_pages,
        current_passages=report.current_passages,
        estimated_tokens=report.estimated_tokens,
        estimated_cost_eur=report.estimated_cost_eur,
        requeued=report.requeued,
    )
    return report


async def _main(*, apply: bool) -> RereadReport:
    """One pass with the application's models and tariffs, its clients closed after it.

    The tariffs load as a worker's do at start (``refresh_pricing_cache``, which also
    republishes the shared price blob, unchanged): the estimate is the ledger's reading.
    """
    from src.infrastructure.cache.pricing_cache import refresh_pricing_cache
    from src.infrastructure.cache.redis import close_redis
    from src.infrastructure.database.registry import import_all_models
    from src.infrastructure.database.session import engine

    import_all_models()
    try:
        await refresh_pricing_cache()
        return await run(apply=apply)
    finally:
        await close_redis()
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    """Run one pass from the command line and print its counts.

    Args:
        argv: The arguments (``--apply``), the process's own when None.

    Returns:
        The exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--apply", action="store_true", help="put the selected documents back in the queue"
    )
    args = parser.parse_args(argv)
    report = asyncio.run(_main(apply=args.apply))
    print(f"examined PDFs (ready, no page read by OCR): {report.examined}")
    print(f"originals missing: {report.missing}")
    print(f"unreadable files: {report.unreadable}")
    print(f"with a page OCR would read (left alone): {report.with_scans}")
    print(f"already read with their tables: {report.already_read}")
    print(f"selected documents: {len(report.selected)}")
    print(f"pages with a table: {report.table_pages}")
    print(f"current passages of the selection: {report.current_passages}")
    print(f"estimated embedding: {report.estimated_tokens} tokens, {report.estimated_cost_eur} EUR")
    print(f"requeued: {report.requeued}" + ("" if args.apply else " (report only, no --apply)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

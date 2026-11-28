"""
RAG document processing pipeline.

Background task that extracts text from uploaded documents, splits into
chunks, generates embeddings via GeminiRetrievalEmbeddings, and persists
vector-indexed chunks to the rag_chunks table.

Launched via safe_fire_and_forget after document upload.

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import structlog
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import UsageLimitExceededError

# Re-exported: the conversion lives in the core (one door, ADR-291), and the
# kept answers import it from here as they always did.
from src.core.html_markdown import html_to_markdown as html_to_markdown
from src.domains.rag_spaces.bookmark_processing_guard import (
    BookmarkProcessingStopped,
    require_bookmark_processing,
    settle_stopped_bookmark,
)
from src.domains.rag_spaces.embedding import get_rag_embeddings
from src.domains.rag_spaces.extraction import extraction_failure
from src.domains.rag_spaces.generation_repository import RAGGenerationRepository
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import (
    RAGChunk,
    RAGDocument,
    RAGDocumentErrorCode,
    RAGDocumentSourceType,
    RAGDocumentStatus,
)
from src.domains.rag_spaces.ocr_indexing import OcrUnavailable, read_for_indexing
from src.domains.rag_spaces.processing_admission import (
    admit_document,
    close_processing,
    pause_processing,
    processing_renewal,
)
from src.domains.rag_spaces.processing_embeddings import embed_passages
from src.domains.rag_spaces.publication import (
    DocumentPublication,
    capture_publication,
    close_publication,
)
from src.domains.rag_spaces.repository import (
    RAGChunkRepository,
    RAGDocumentRepository,
    RAGSpaceRepository,
)
from src.domains.rag_spaces.source_document_lease import require_source_document
from src.domains.rag_spaces.source_worker_lease import (
    NATIVE_DOCUMENT_WORKER_PREFIX,
    SourceLeaseLost,
    is_native_source_worker,
    native_source_limit,
)
from src.domains.rag_spaces.source_worker_runtime import source_worker_external
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.domains.rag_spaces.synced_replacement import SyncedReplacement
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.embedding_context import (
    get_embedding_context,
    restore_embedding_context,
    set_embedding_context,
)
from src.infrastructure.llm.gemini_embeddings import (
    billed_embedding_usage,
)
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_document_chunks_total,
    rag_document_processing_duration_seconds,
    rag_document_upload_size_bytes,
    rag_documents_processed_total,
    rag_documents_total_count,
    rag_embedding_tokens_total,
)

logger = structlog.get_logger(__name__)

# Per-process worker identity for the durable-job lease (audit F001). Identifies
# the lease holder so heartbeats and the reaper can tell whose claim is whose.
_WORKER_ID = f"rag-worker-{os.getpid()}"

# Maximum number of chunks to embed in a single API call.
# Gemini Embeddings API batch limit; 100 chunks of ~1000 chars
# is well within that limit while still being efficient.
EMBEDDING_BATCH_SIZE = 100


# ============================================================================
# Processing Pipeline
# ============================================================================


@dataclass(frozen=True, slots=True)
class _Refusal:
    """Why a document yields nothing to embed — a permanent failure, said by its code."""

    message: str
    code: RAGDocumentErrorCode


@dataclass(frozen=True, slots=True)
class _Passages:
    """The passages to embed, and the row's OCR facts (None: reused, the row keeps its own)."""

    texts: list[str]
    ocr: dict[str, object] | None = None


def _split_into_passages(text: str) -> list[str]:
    """The document's text cut where a reader would cut it, under the configured size."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.rag_spaces_chunk_size,
        chunk_overlap=settings.rag_spaces_chunk_overlap,
        length_function=len,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return splitter.split_text(text)


def _prepared_passages(text: str, ocr: dict[str, object] | None = None) -> _Passages | _Refusal:
    """An extracted or source-owned rendering must yield actual indexable passages."""
    passages = _split_into_passages(text)
    if not passages:
        return _Refusal("No chunks produced after splitting", RAGDocumentErrorCode.NO_CHUNKS)
    return _Passages(passages, ocr)


async def _passages_to_embed(
    document: RAGDocument,
    chunk_repo: RAGChunkRepository,
    *,
    file_path: Path,
    content_type: str,
    renewal: Callable[[], Awaitable[None]] | None,
    reuse_passages: bool = True,
    source_text: str | None = None,
) -> _Passages | _Refusal:
    """The passages to embed for a document, or why there are none.

    The original's words, read through the door (``ocr_indexing``: OCR where they are
    pictures, billed to the owner) and split — or, when the original is gone (erased with a
    container, ADR-395) or was read by OCR already, the passages stored for the document's own
    generation: they are the texts the search reads, so a reindex re-encodes them, the document
    stays searchable without its file and a scan is never paid for twice. A document with
    neither is ``file_missing``.

    Args:
        document: The row (its ``embedding_model`` names the generation to reuse).
        chunk_repo: The passages' repository.
        file_path: Where the original lives.
        content_type: Its MIME type, for the extractor.
        renewal: Keeps the source lease alive while the extraction runs.
        source_text: Authoritative captured rendering when a managed original is absent.

    Returns:
        The passages in reading order, or the refusal to record.

    Raises:
        SourceLeaseLost: The source lease was lost during the extraction.
        UsageLimitExceededError: A ceiling stood in the way of OCR: the document waits.
        OcrUnavailable: Every OCR call failed: the durable job retries the document.
    """
    if source_text is not None:
        return _prepared_passages(source_text)
    present = await asyncio.to_thread(file_path.exists)
    if not present or (reuse_passages and document.ocr_pages):
        stored = (
            await chunk_repo.passages_of(document.id, document.embedding_model)
            if reuse_passages
            else []
        )
        if stored:
            logger.info(
                "rag_document_reembedded_from_passages",
                document_id=str(document.id),
                passages=len(stored),
            )
            return _Passages(stored)
        if not present:
            return _Refusal("File not found on disk", RAGDocumentErrorCode.FILE_MISSING)
    try:
        # The door owns its disk threads; its model calls stay cancellable when the lease is lost.
        indexed = await source_worker_external(
            lambda: read_for_indexing(
                document,
                file_path,
                content_type,
                max_inflated_mb=settings.rag_spaces_max_inflated_mb,
            ),
            renewal=renewal,
        )
    except SourceLeaseLost, UsageLimitExceededError, OcrUnavailable:
        raise
    except Exception as e:
        message, code = extraction_failure(e)
        return _Refusal(message, code)
    if indexed.refusal is not None:
        return _Refusal(*indexed.refusal)
    return _prepared_passages(indexed.text, indexed.columns())


async def process_document(
    document_id: UUID,
    space_id: UUID,
    user_id: UUID,
    filename: str,
    original_filename: str,
    content_type: str,
    *,
    replacement: SyncedReplacement | None = None,
) -> bool:
    """
    Background task to process an uploaded document.

    Pipeline:
    1. Extract text from file
    2. Split into chunks
    3. Generate embeddings (batch)
    4. Persist chunks to rag_chunks table
    5. Update document status to ready

    This function creates its own DB session via get_db_context()
    and sets the embedding tracking context for cost attribution.

    Returns:
        True only when the document reached RAGDocumentStatus.READY. Any early
        exit or caught error returns False — the function never re-raises, so
        callers that need to count failures MUST read this return value rather
        than rely on an exception (audit F001 follow-up: process_document
        swallows its own exceptions).
    """
    start_time = time.time()
    # No display name at INFO: since ADR-262 it may be a mail subject, and
    # since the kept-answers projection the person's own request.
    logger.info(
        "rag_document_processing_started",
        document_id=str(document_id),
        space_id=str(space_id),
        content_type=content_type,
    )

    # Set embedding tracking context for cost attribution
    previous_embedding_context = get_embedding_context()
    set_embedding_context(
        user_id=str(user_id),
        session_id=f"rag_index_{document_id}",
        conversation_id=None,
    )

    # Track previous status for gauge transitions (processing or reindexing)
    previous_status = RAGDocumentStatus.PROCESSING
    is_bookmark = False
    published = False
    publication: DocumentPublication | None = None
    holds_lease: bool | None = None
    retirement_id: UUID | None = None
    worker_id = (
        f"{NATIVE_DOCUMENT_WORKER_PREFIX}{uuid4().hex}"
        if is_native_source_worker()
        else f"{_WORKER_ID}-{uuid4().hex}"
    )
    if replacement is not None:
        replacement = replacement.fresh_claim()
        worker_id = replacement.worker_id

    try:
        async with get_db_context() as db:
            doc_repo = RAGDocumentRepository(db)
            chunk_repo = RAGChunkRepository(db)

            # Fetch document
            document = await doc_repo.get_by_id(document_id)
            if not document:
                logger.error(
                    "rag_document_not_found_for_processing",
                    document_id=str(document_id),
                )
                return False

            previous_status = document.status
            is_bookmark = document.source_type == RAGDocumentSourceType.BOOKMARK
            if is_bookmark:
                if document.status != RAGDocumentStatus.PENDING:
                    return False
                worker_id = f"bookmark-doc-{uuid4().hex}"
                await require_bookmark_processing(db, document_id, user_id, space_id)
            holds_lease = await admit_document(
                db,
                document,
                user_id=user_id,
                space_id=space_id,
                worker_id=worker_id,
                replacement=replacement,
            )
            if holds_lease is None:
                logger.info("rag_document_claim_contended", document_id=str(document_id))
                return False
            renewal = processing_renewal(document_id, worker_id, replacement)

            # The reads (and the claim) end here: extraction and embedding take
            # seconds to minutes, and no transaction may wait on them (ADR-304).
            # The chunk swap below opens its own, committed with the status.
            await db.commit()

            file_path = await asyncio.to_thread(stored_file_path, user_id, space_id, filename)
            publication = await capture_publication(
                document.source_type,
                document_id,
                user_id,
                space_id,
                file_path,
                allow_source_fallback=replacement is None,
            )
            # 1-2. The passages to embed: the original's text, split — or, when
            # the original is gone, the passages already stored (ADR-395).
            passages = await _passages_to_embed(
                document,
                chunk_repo,
                file_path=file_path,
                content_type=content_type,
                renewal=renewal,
                reuse_passages=replacement is None,
                source_text=publication.fallback_text if publication is not None else None,
            )
            if isinstance(passages, _Refusal):
                if replacement is None:
                    await _mark_document_error(
                        doc_repo,
                        document,
                        db,
                        passages.message,
                        code=passages.code,
                        worker_id=worker_id,
                    )
                return False
            chunk_texts = passages.texts

            max_chunks = native_source_limit(
                settings.rag_spaces_max_chunks_per_document, "max_chunks"
            )
            if len(chunk_texts) > max_chunks:
                if replacement is None:
                    await _mark_document_error(
                        doc_repo,
                        document,
                        db,
                        f"Document produces {len(chunk_texts)} chunks, exceeding limit of {max_chunks}",
                        code=RAGDocumentErrorCode.TOO_MANY_CHUNKS,
                        worker_id=worker_id,
                    )
                return False

            logger.debug(
                "rag_document_chunks_created",
                document_id=str(document_id),
                chunk_count=len(chunk_texts),
            )

            # 4. Generate embeddings in batches to avoid API size limits
            generation_attempt, generation = await RAGGenerationRepository(db).processing_target(
                space_id
            )
            embeddings_model = get_rag_embeddings(generation)
            if (
                embeddings_model.model_name != generation.model.removeprefix("models/")
                or embeddings_model.output_dimensionality != generation.dimensions
            ):
                raise ValueError("Embedding client does not match its captured generation")
            embedding_vectors = await embed_passages(
                db,
                document,
                user_id,
                chunk_texts,
                embeddings_model,
                batch_size=EMBEDDING_BATCH_SIZE,
                worker_id=worker_id if holds_lease else None,
                renewal=renewal,
                publication=publication,
            )
            if any(len(vector) != generation.dimensions for vector in embedding_vectors):
                raise ValueError("Embedding provider returned a different vector dimension")

            # 5. Build chunk objects
            model_name = generation.model
            chunk_objects = []
            for idx, (chunk_text, embedding_vec) in enumerate(
                zip(chunk_texts, embedding_vectors, strict=True)
            ):
                chunk_objects.append(
                    RAGChunk(
                        document_id=document_id,
                        space_id=space_id,
                        user_id=user_id,
                        chunk_index=idx,
                        content=chunk_text,
                        embedding=embedding_vec,
                        embedding_model=model_name,
                        metadata_={
                            "original_filename": original_filename,
                            "content_type": content_type,
                            "chunk_index": idx,
                            "total_chunks": len(chunk_texts),
                        },
                    )
                )

            # 6. Atomic chunk swap (audit F001): delete the document's existing
            # chunks and insert the freshly-embedded ones in the SAME transaction
            # (committed together at step 8), so retrieval never sees a reprocessed
            # document with zero chunks. For a first-time upload the delete is a
            # no-op; for a recovery/reindex reprocess it replaces atomically.
            #
            # AC-001 generational continuity: when the space's serving pointer
            # pins a DIFFERENT generation than the one being written (a
            # same-dimension reindex builds the NEW model while the OLD stays
            # served), replace ONLY the target generation so the served
            # generation survives side by side. Idempotent on retry: a re-run
            # clears just the partial new-generation chunks, never the old ones.
            if is_bookmark:
                await require_bookmark_processing(
                    db, document_id, user_id, space_id, worker_id=worker_id if holds_lease else None
                )
            state = await RAGGenerationRepository(db).require_publication(
                space_id, generation_attempt
            )
            space_repo = RAGSpaceRepository(db)
            if publication is not None:
                await publication.publish(db)
            if replacement is not None:
                await replacement.require(db)
            else:
                await require_source_document(db, document_id, worker_id)
            serving_model = await space_repo.get_serving_model(space_id)
            if state is not None or (serving_model is not None and serving_model != model_name):
                await chunk_repo.delete_by_document_and_model(
                    document_id, model_name, generation.dimensions
                )
            else:
                await chunk_repo.delete_by_document(document_id)
            await chunk_repo.bulk_create_chunks(chunk_objects)

            # 7. The document's tokens and cost are what the embedder BILLED for
            # these chunks — the client's own count and the administered tariff
            # — never a second estimate (the OpenAI tokenizer and price table
            # used here understated every Gemini-embedded document ~7x).
            total_embedding_tokens, embedding_cost_eur = billed_embedding_usage(
                embeddings_model.model_name, chunk_texts
            )
            embedding_cost_eur = round(embedding_cost_eur, 6)

            # 8. Update document status with token/cost tracking
            await doc_repo.update(
                document,
                {
                    **(replacement.values if replacement is not None else {}),
                    "status": RAGDocumentStatus.READY,
                    "chunk_count": len(chunk_objects),
                    "embedding_model": model_name,
                    "embedding_rebuild_id": generation_attempt,
                    "embedding_tokens": total_embedding_tokens,
                    "embedding_cost_eur": embedding_cost_eur,
                    **(passages.ocr or {}),
                    "error_message": None,
                    "error_code": None,
                    # Durable-job completion: clear the lease and reset the retry
                    # budget so a later reprocess starts fresh (part of the same
                    # atomic transaction as the chunk swap).
                    "attempts": 0,
                    "lease_expires_at": None,
                    "worker_id": None,
                    "heartbeat_at": None,
                },
            )
            if replacement is not None:
                retirement_id = await replacement.publish_file(db)
            await db.commit()
            published = True

            duration = time.time() - start_time

            # Prometheus metrics
            rag_documents_processed_total.labels(status="success").inc()
            rag_documents_total_count.labels(status=previous_status).dec()
            rag_documents_total_count.labels(status="ready").inc()
            rag_document_processing_duration_seconds.observe(duration)
            rag_document_chunks_total.observe(len(chunk_objects))
            rag_document_upload_size_bytes.labels(content_type=content_type).observe(
                document.file_size
            )
            rag_embedding_tokens_total.labels(operation="index").inc(total_embedding_tokens)

            logger.info(
                "rag_document_processing_complete",
                document_id=str(document_id),
                chunk_count=len(chunk_objects),
                duration_seconds=round(duration, 2),
                embedding_model=model_name,
            )
            return True

    except UsageLimitExceededError:
        await pause_processing(document_id, worker_id)
        return False
    except BookmarkProcessingStopped:
        try:
            async with get_db_context() as db:
                await settle_stopped_bookmark(db, document_id, user_id, space_id, worker_id)
        except Exception:
            logger.exception("bookmark_processing_settle_pending", document_id=str(document_id))
        logger.warning("bookmark_processing_stopped", document_id=str(document_id))
        return False
    except SourceLeaseLost:
        logger.warning("rag_document_source_lease_lost", document_id=str(document_id))
        return False
    except Exception as e:
        logger.exception(
            "rag_document_processing_failed",
            document_id=str(document_id),
        )
        # Transient failure (e.g. embedding API error): bounded retry. Back to
        # PENDING for the reaper to re-drive, or ERROR (dead-letter) once attempts
        # reach the bound. Permanent failures above already dead-lettered via
        # _mark_document_error (retrying them cannot help).
        if replacement is not None:
            return False
        try:
            async with get_db_context() as db:
                await require_source_document(db, document_id, worker_id)
                jobs = RAGJobsRepository(db)
                new_status = await jobs.fail_or_retry_document(
                    document_id,
                    f"Processing failed: {e}",
                    1 if is_native_source_worker() else settings.rag_job_max_attempts,
                    worker_id=worker_id,
                )
                if new_status == RAGDocumentStatus.ERROR:
                    rag_documents_processed_total.labels(status="error").inc()
        except Exception:
            logger.error(
                "rag_document_error_status_update_failed",
                document_id=str(document_id),
            )
        return False

    finally:
        restore_embedding_context(previous_embedding_context)
        try:
            await finish_owned_task(
                asyncio.create_task(
                    close_processing(
                        document_id,
                        worker_id,
                        replacement,
                        admitted=holds_lease is not None,
                        published=published,
                        retirement_id=retirement_id,
                    )
                )
            )
        finally:
            await close_publication(publication, published=published)


async def _mark_document_error(
    doc_repo: RAGDocumentRepository,
    document: RAGDocument,
    db: AsyncSession,
    error_message: str,
    *,
    code: RAGDocumentErrorCode,
    worker_id: str | None = None,
) -> None:
    """Mark a document as error — the technical message and its code — and update the gauges.

    Args:
        doc_repo: The documents repository.
        document: The failed document.
        db: The session to commit on.
        error_message: The technical detail, kept for support.
        code: Why it failed, in the closed vocabulary the frontend translates.
    """
    previous_status = document.status
    if worker_id is not None:
        await require_source_document(db, document.id, worker_id)
    await doc_repo.update(
        document,
        {
            "status": RAGDocumentStatus.ERROR,
            "error_message": error_message,
            "error_code": code.value,
        },
    )
    await db.commit()
    rag_documents_processed_total.labels(status="error").inc()
    rag_documents_total_count.labels(status=previous_status).dec()
    rag_documents_total_count.labels(status="error").inc()

    logger.warning(
        "rag_document_processing_error",
        document_id=str(document.id),
        error_code=code.value,
    )

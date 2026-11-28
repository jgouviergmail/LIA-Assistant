"""Per-file Drive ingestion, shared by the full folder sync and the push reindex.

Extracted from ``drive_sync.py`` (frozen at its audited size) so that ONE
implementation downloads or exports a Drive file, writes it under the
space's storage tree and creates the PENDING ``RAGDocument`` the durable
processing pipeline claims — whether the caller walked a whole folder
(``sync_folder_background``) or received the changed file ids from a push
notification (``drive_push.reindex_from_push``, ADR-261 P2). Two readings of
"how a Drive file becomes a document" would diverge (ADR-255).

A download is a network call and never runs inside a transaction: the reads
that decide it end first (ADR-304 — a pooled connection held while Google
answers is the ``idle in transaction`` measured in production).

The two source-agnostic steps — storing bytes as a PENDING document
(``create_pending_document``) and discarding a synced document with its file
and chunks (``discard_document``) — are shared with the mail source
(``mail_sync.py``, ADR-262). Deletion of a Drive document keeps its single
implementation (``remove_drive_document``).
"""

from __future__ import annotations

import asyncio
import uuid as uuid_mod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Literal, NotRequired, TypedDict
from uuid import UUID

import structlog
from prometheus_client import Counter
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    RAG_DRIVE_GOOGLE_EXPORT_MAP,
    RAG_DRIVE_REGULAR_FILE_MAP,
)
from src.domains.rag_spaces.document_access import originals_present
from src.domains.rag_spaces.file_lifecycle import (
    FileWriteReceipt,
    capture_file,
    cleanup_retired_files,
    close_failed_file,
    observe_file,
    reserve_file,
)
from src.domains.rag_spaces.file_repository import RAGFileRepository
from src.domains.rag_spaces.models import (
    RAGDocument,
    RAGDocumentErrorCode,
    RAGDocumentSourceType,
    RAGDocumentStatus,
)
from src.domains.rag_spaces.processing import process_document
from src.domains.rag_spaces.repository import RAGDocumentRepository
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    current_source_worker,
    is_native_source_worker,
    native_source_limit,
    require_source_target,
    require_source_worker,
)
from src.domains.rag_spaces.source_worker_runtime import (
    process_source_batch,
    source_worker_external,
)
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.domains.rag_spaces.synced_document_deletion import (
    discard_synced_document,
    lock_synced_document,
)
from src.domains.rag_spaces.synced_replacement import SyncedReplacement
from src.domains.users.file_writers import account_file_write
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.llm.embedding_patience import patient_embeddings
from src.infrastructure.observability.metrics_rag_spaces import rag_drive_sync_files_total

logger = structlog.get_logger(__name__)

_PROCESS_CONCURRENCY = 5


def is_supported_drive_file(drive_file: dict[str, Any]) -> bool:
    """Whether the pipeline knows how to read this MIME type."""
    mime_type = drive_file.get("mimeType", "")
    return mime_type in RAG_DRIVE_GOOGLE_EXPORT_MAP or mime_type in RAG_DRIVE_REGULAR_FILE_MAP


#: A refusal a second reading of the SAME source would pay for again: every page of pictures was
#: sent and none came back transcribed (ADR-400). Kept until the source changes, never re-read — and
#: re-paid — at every sync; any other failure is read again, as it always was.
_PAID_TO_REPEAT: Final = frozenset({RAGDocumentErrorCode.OCR_UNREADABLE})


def is_current(
    existing: RAGDocument,
    *,
    stored_stamp: datetime | None,
    source_stamp: datetime | None,
) -> bool:
    """Whether a synced document still says what its source says.

    ONE rule for every synced source (Drive files, Gmail threads): current when
    READY — or refused for a reason a new reading would only pay for again
    (``_PAID_TO_REPEAT``) — both stamps exist and the stored one is not older; a
    missing stamp reads as changed — re-reading the source is the safe side. Whether its
    original is still STORED is the other half, a filesystem fact the caller
    reads off the event loop (``originals_present``): a current document whose
    original was lost gets its file back in place (:func:`restore_in_place`,
    ADR-395) — same row, same passages, nothing embedded again.
    """
    settled = existing.status == RAGDocumentStatus.READY or (
        existing.status == RAGDocumentStatus.ERROR and existing.error_code in _PAID_TO_REPEAT
    )
    return (
        settled
        and stored_stamp is not None
        and source_stamp is not None
        and stored_stamp >= source_stamp
    )


def is_unchanged(existing: RAGDocument, drive_file: dict[str, Any]) -> bool:
    """Whether a synced document still says what its Drive file says.

    ONE predicate, read by the ingest (skip, or restore in place) and by the
    preflight (count): :func:`is_current` on the Drive stamps.
    """
    return is_current(
        existing,
        stored_stamp=existing.drive_modified_time,
        source_stamp=parse_rfc3339(drive_file.get("modifiedTime")),
    )


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Outcome of one file: ``queued`` carries the ``process_document`` kwargs.

    Attributes:
        outcome: ``queued`` | ``restored`` (unchanged, its lost original written
            back in place) | ``skipped`` (unchanged, limit, empty) | ``failed``.
        process_kwargs: The arguments the processing pipeline needs, when queued.
    """

    outcome: str
    process_kwargs: DocumentProcessingArgs | None = None


class DocumentProcessingArgs(TypedDict):
    """The exact runtime boundary consumed by document processing."""

    document_id: UUID
    space_id: UUID
    user_id: UUID
    filename: str
    original_filename: str
    content_type: str
    replacement: NotRequired[SyncedReplacement]


# ============================================================================
# Source-agnostic document steps (Drive files, mail threads)
# ============================================================================


def _write_stored_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(content)


def parse_rfc3339(value: str | None) -> datetime | None:
    """A Google ``modifiedTime``/``updated`` stamp as an aware datetime (or None)."""
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def discard_document(
    db: AsyncSession, document: RAGDocument, *, user_id: UUID, space_id: UUID
) -> None:
    """Delete a synced row and chunks, then its file after acknowledged commit.

    Disk I/O runs off the event loop; the row and chunks go in one commit.
    """
    await require_source_worker(db)
    scope = current_source_worker()
    if scope is not None and (
        document.user_id != scope.actor_id
        or document.space_id != scope.space_id
        or user_id != scope.actor_id
        or space_id != scope.space_id
    ):
        raise SourceLeaseLost("Native deletion targets another document owner or parent")
    if scope is not None:
        reference = document.drive_source_id if scope.kind == "drive" else document.mail_source_id
        if reference is not None and reference != scope.source_id:
            raise SourceLeaseLost("Native deletion targets another linked source")
    await discard_synced_document(db, document, user_id, space_id)


async def restore_in_place(
    db: AsyncSession, document: RAGDocument, content: bytes, *, user_id: UUID, space_id: UUID
) -> None:
    """Restore a lost original without exposing partial bytes (ADR-395 §7).

    The document is unchanged at its source: its row and its passages are what
    the search serves. A new opaque file is written and closed before its name
    replaces the missing original in the existing row. No passages are embedded
    again, and a failed or killed writer cannot expose a partial original.

    Args:
        db: Caller-owned session (committed here).
        document: The READY document whose stored original is gone.
        content: The source's current bytes (or rendering) of that document.
        user_id: Owner.
        space_id: The document's space.
    """
    await db.commit()
    async with account_file_write(db, user_id):
        await require_source_worker(db)
        await lock_synced_document(db, document, user_id, space_id)
        old_filename, old_digest = await capture_file(document.filename, user_id, space_id)
        if old_digest is not None:
            await db.commit()
            return
        filename = f"{uuid_mod.uuid4().hex}{Path(document.filename).suffix}"
        path = await asyncio.to_thread(stored_file_path, user_id, space_id, filename)
        ticket = await reserve_file(user_id, space_id, filename)
        try:
            await finish_owned_task(
                asyncio.create_task(asyncio.to_thread(_write_stored_file, path, content))
            )
            _, digest = await capture_file(filename, user_id, space_id)
            if digest is None:
                raise FileNotFoundError("The completed restoration is no longer present")
            await observe_file(ticket, digest)
            await require_source_worker(db)
            await lock_synced_document(db, document, user_id, space_id)
            await RAGDocumentRepository(db).update(
                document, {"filename": filename, "file_size": len(content)}
            )
            repository = RAGFileRepository(db)
            await repository.publish(ticket)
            retirement = await repository.retire(user_id, space_id, old_filename, old_digest)
            await db.commit()
        except (Exception, asyncio.CancelledError) as error:
            await finish_owned_task(
                asyncio.create_task(
                    close_failed_file(db, ticket, unwritten=isinstance(error, FileExistsError))
                )
            )
            raise
        await cleanup_retired_files(only_ids=(retirement,))


async def create_pending_document(
    db: AsyncSession,
    *,
    space_id: UUID,
    user_id: UUID,
    content: bytes,
    extension: str,
    original_name: str,
    content_type: str,
    source_fields: dict[str, Any],
    replaces: RAGDocument | None = None,
    commit: bool = True,
    file_receipt: FileWriteReceipt | None = None,
) -> DocumentProcessingArgs:
    """Store source bytes and queue a new document or a revision of an existing one.

    Shared by every synced source: the stored filename is a UUID
    (anti-traversal), the row is PENDING so the durable pipeline claims it
    atomically (audit F001). An existing document remains served while its new
    revision waits for processing. This never embeds; the returned kwargs are
    exactly what ``process_document`` needs.

    Args:
        db: Caller-owned session (committed here).
        space_id: Target space.
        user_id: Owner.
        content: The bytes to store.
        extension: Stored-file extension, dot included (``.md``, ``.pdf``).
        original_name: Display name (never used on disk).
        content_type: MIME type the extractor will read.
        source_fields: Provenance columns (``source_type``, the source id and
            the remote identifiers).
        replaces: Existing document retained until successful revision publication.
        commit: Publish here, or let a managed projection commit its reference atomically.
        file_receipt: Required for deferred publication; its owner reconciles a failed commit.

    Returns:
        The ``process_document`` kwargs, including the revision contract when replacing.
    """
    if not commit and file_receipt is None:
        raise ValueError("Deferred document publication requires a file receipt")
    async with account_file_write(db, user_id):
        await require_source_worker(db)
        require_source_target(user_id, space_id, source_fields)
        previous_file: tuple[str, str | None] | None = None
        await _require_native_capacity(db, space_id, len(content), replaces is not None)
        if replaces is not None:
            await lock_synced_document(db, replaces, user_id, space_id)
            previous_file = await capture_file(replaces.filename, user_id, space_id)
        stored_filename = f"{uuid_mod.uuid4().hex}{extension}"
        file_path = await asyncio.to_thread(stored_file_path, user_id, space_id, stored_filename)
        ticket = await reserve_file(user_id, space_id, stored_filename)
        if file_receipt is not None:
            file_receipt.ticket = ticket
        try:
            await finish_owned_task(
                asyncio.create_task(asyncio.to_thread(_write_stored_file, file_path, content))
            )
            await require_source_worker(db)
            _, written_digest = await capture_file(stored_filename, user_id, space_id)
            if written_digest is None:
                raise FileNotFoundError("Written candidate disappeared")
            await observe_file(ticket, written_digest)
            values: dict[str, object] = {
                "filename": stored_filename,
                "original_filename": original_name,
                "file_size": len(content),
                "content_type": content_type,
                **source_fields,
            }
            document = replaces or await RAGDocumentRepository(db).create(
                {
                    "space_id": space_id,
                    "user_id": user_id,
                    "status": RAGDocumentStatus.PENDING,
                    **values,
                }
            )
            await require_source_worker(db)
            if replaces is None:
                await RAGFileRepository(db).publish(ticket)
            if commit:
                await db.commit()
        except (Exception, asyncio.CancelledError) as error:
            await finish_owned_task(
                asyncio.create_task(
                    close_failed_file(db, ticket, unwritten=isinstance(error, FileExistsError))
                )
            )
            raise
        kwargs: DocumentProcessingArgs = {
            "document_id": document.id,
            "space_id": space_id,
            "user_id": user_id,
            "filename": stored_filename,
            "original_filename": original_name,
            "content_type": content_type,
        }
        if previous_file is not None:
            _, digest = await capture_file(stored_filename, user_id, space_id)
            kwargs["replacement"] = SyncedReplacement(
                document_id=document.id,
                user_id=user_id,
                space_id=space_id,
                previous_filename=previous_file[0],
                previous_updated_at=document.updated_at,
                previous_status=document.status,
                previous_digest=previous_file[1],
                filename=stored_filename,
                file_digest=digest,
                values=values,
                file_ticket=ticket,
            )
        return kwargs


#: Where a synced item's document stands before the source is read again:
#: none yet, current and whole, current with its stored original lost, or out
#: of date at its source.
Standing = Literal["absent", "whole", "lost", "stale"]


async def synced_standing(
    existing: RAGDocument | None, says_the_source: Callable[[RAGDocument], bool]
) -> Standing:
    """Where an item's document stands — ONE reading for every synced source.

    Args:
        existing: The item's document, if it has one.
        says_the_source: Whether that document still says what the source says
            (:func:`is_current` on the source's own stamps).

    Returns:
        ``absent``, ``whole``, ``lost`` (its original gone, ADR-395) or ``stale``.
    """
    if existing is None:
        return "absent"
    if not says_the_source(existing):
        return "stale"
    return "whole" if (await originals_present([existing]))[existing.id] else "lost"


async def store_synced(
    db: AsyncSession,
    existing: RAGDocument | None,
    *,
    lost_only: bool,
    content: bytes,
    extension: str,
    original_name: str,
    content_type: str,
    source_fields: dict[str, Any],
    user_id: UUID,
    space_id: UUID,
    counter: Counter,
) -> IngestResult:
    """Store what the source holds for one item — ONE door for every synced source.

    Only its original lost, read in the same type: written back in place
    (:func:`restore_in_place`), the row and its passages kept — a type that
    changed (an export rule moved between releases) is a change, never bytes
    of one format under the name of another. Otherwise a new PENDING document,
    or a staged revision of the existing document. Its serving copy remains
    intact until the processing pipeline atomically publishes the new bytes,
    metadata and passages. The source job owns recovery of an interrupted revision.

    Args:
        db: Caller-owned session (committed by the steps).
        existing: The item's current document, if any.
        lost_only: The item is current at its source; only its file was lost.
        content: The bytes (or rendering) to store.
        extension: Stored-file extension, dot included.
        original_name: Display name.
        content_type: MIME type the extractor will read.
        source_fields: Provenance columns of a new document.
        user_id: Owner.
        space_id: The item's space.
        counter: The source's per-item metric (``result`` label).

    Returns:
        ``restored``, or ``queued`` with the processing kwargs.
    """
    native = is_native_source_worker()
    in_place = existing is not None and existing.content_type == content_type
    if lost_only and in_place and existing is not None and not native:
        await restore_in_place(db, existing, content, user_id=user_id, space_id=space_id)
        counter.labels(result="restored").inc()
        return IngestResult("restored")
    kwargs = await create_pending_document(
        db,
        space_id=space_id,
        user_id=user_id,
        content=content,
        extension=extension,
        original_name=original_name,
        content_type=content_type,
        source_fields=source_fields,
        replaces=existing,
    )
    return IngestResult("queued", kwargs)


async def _require_native_capacity(
    db: AsyncSession, space_id: UUID, content_size: int, replacing: bool
) -> None:
    if current_source_worker() is None:
        return
    if content_size > native_source_limit(
        settings.rag_spaces_max_file_size_mb * 1024 * 1024, "max_file_bytes"
    ):
        raise RuntimeError("Native content exceeds the approved file bound")
    if replacing:
        return
    count = await RAGDocumentRepository(db).count_for_space(space_id)
    if count >= native_source_limit(settings.rag_spaces_max_docs_per_space, "max_documents"):
        raise RuntimeError("Native destination capacity is exhausted")


async def _close_queued_replacements(queued: list[DocumentProcessingArgs]) -> None:
    """Close candidates after the batch joined, including jobs never admitted by its semaphore."""
    for arguments in queued:
        replacement = arguments.get("replacement")
        if replacement is not None:
            # A successful/lost-ACK publication consumed its ticket; a different
            # live owner retains its file. The closer checks canonical SQL state.
            await replacement.close(published=False, retirement_id=None)


async def process_queued(
    process_kwargs: list[DocumentProcessingArgs],
    *,
    source_id: UUID,
    source_table: str,
    counter: Counter = rag_drive_sync_files_total,
    processor: Callable[..., Awaitable[bool]] = process_document,
) -> tuple[int, int]:
    """Embed the documents a source queued, under that source's lease.

    The one door a source's documents embed through in bulk (full syncs, push
    windows, history passes). It NAMES its source, with no default: embedding
    is the long part of a sync, and a caller that embedded without keeping its
    lease let the reaper start a second sync beside it (``process_source_batch``).
    It is also where the work declares itself patient with the embedding
    provider (``patient_embeddings``): nothing here is on anybody's turn.

    Args:
        process_kwargs: One ``process_document`` argument set per document.
        source_id: The syncing source the documents belong to.
        source_table: Its table (``DRIVE_SOURCE_TABLE`` or ``MAIL_SOURCE_TABLE``).
        counter: The source's per-item metric (``result`` label): Drive files
            by default, mail threads for the label source (ADR-262).
        processor: What embeds one document; never raises in production.

    Returns:
        ``(synced, failed)``: documents that reached READY, and the others.
    """
    if not process_kwargs:
        return 0, 0
    sem = asyncio.Semaphore(_PROCESS_CONCURRENCY)

    async def bounded(**kwargs: object) -> bool:
        async with sem:
            return await processor(**kwargs)

    # Bulk work, declared: a quota refusal names its own delay, and these
    # documents serve it instead of failing a second later (ADR-254 amendment
    # 2026-11-10). The lease is kept on a timer for the same reason — a
    # document may now last longer than it.
    with patient_embeddings():
        try:
            results = await process_source_batch(
                source_id,
                table=source_table,
                factory=lambda: asyncio.gather(
                    *(bounded(**kwargs) for kwargs in process_kwargs), return_exceptions=True
                ),
            )
        except Exception, asyncio.CancelledError:
            await finish_owned_task(asyncio.create_task(_close_queued_replacements(process_kwargs)))
            raise
    synced = sum(1 for r in results if r is True)
    for index, result in enumerate(results):
        if result is True:
            counter.labels(result="synced").inc()
        else:
            counter.labels(result="failed").inc()
            logger.error(
                "rag_drive_document_processing_failed",
                document_id=str(process_kwargs[index]["document_id"]),
                error_type=type(result).__name__ if isinstance(result, BaseException) else None,
            )
    return synced, len(results) - synced


# ============================================================================
# Drive files
# ============================================================================


async def _download(client: Any, file_id: str, mime_type: str) -> tuple[bytes, str, str]:
    """Export a Google-native file or download a regular one: (bytes, ext, type)."""
    if mime_type in RAG_DRIVE_GOOGLE_EXPORT_MAP:
        export_mime, ext, stored_type = RAG_DRIVE_GOOGLE_EXPORT_MAP[mime_type]
        return await client.export_google_doc(file_id, export_mime), ext, stored_type
    stored_type, ext = RAG_DRIVE_REGULAR_FILE_MAP[mime_type]
    max_bytes = native_source_limit(
        settings.rag_spaces_max_file_size_mb * 1024 * 1024, "max_file_bytes"
    )
    content = await client.get_file_content(file_id, max_size_bytes=max_bytes)
    return content, ext, stored_type


async def ingest_drive_file(
    db: AsyncSession,
    client: Any,
    *,
    space_id: UUID,
    source_id: UUID,
    user_id: UUID,
    drive_file: dict[str, Any],
) -> IngestResult:
    """Download or export one Drive file and create its PENDING document.

    Unchanged files (same ``modifiedTime``) are skipped — or, when only their
    stored original was lost, written back in place; a modified file replaces
    its previous document, chunks and stored file (:func:`store_synced`). The
    document is created PENDING so the durable pipeline claims it atomically
    (audit F001) — this function never embeds.

    Args:
        db: Caller-owned session (committed here after each durable step).
        client: A GoogleDriveClient bound to the user.
        space_id: Target space.
        source_id: The linked folder source.
        user_id: Owner.
        drive_file: The Drive file resource (``id``, ``name``, ``mimeType``,
            ``modifiedTime``).

    Returns:
        The outcome; a failure is logged with its exception and never raises.
    """
    doc_repo = RAGDocumentRepository(db)
    file_id = str(drive_file["id"])
    mime_type = drive_file.get("mimeType", "")
    original_name = drive_file.get("name", "unknown")
    drive_mod_dt = parse_rfc3339(drive_file.get("modifiedTime"))
    try:
        existing = await doc_repo.get_by_drive_file_id(space_id, file_id)
        standing = await synced_standing(existing, lambda doc: is_unchanged(doc, drive_file))
        if standing == "whole":
            rag_drive_sync_files_total.labels(result="skipped").inc()
            return IngestResult("skipped")

        if (
            standing == "absent"
            and await doc_repo.count_for_space(space_id) >= settings.rag_spaces_max_docs_per_space
        ):
            logger.warning("rag_drive_sync_doc_limit", space_id=str(space_id))
            return IngestResult("skipped")

        # The reads above decided; end their transaction before the network
        # call, so no pooled connection waits on Google (ADR-304).
        await db.commit()
        content_bytes, ext, content_type = await source_worker_external(
            lambda: _download(client, file_id, mime_type)
        )
        if not content_bytes:
            logger.warning("rag_drive_sync_empty_content", file_id=file_id)
            return IngestResult("skipped")

        return await store_synced(
            db,
            existing,
            lost_only=standing == "lost",
            content=content_bytes,
            extension=ext,
            original_name=original_name,
            content_type=content_type,
            source_fields={
                "source_type": RAGDocumentSourceType.DRIVE,
                "drive_source_id": source_id,
                "drive_file_id": file_id,
                "drive_modified_time": drive_mod_dt,
            },
            user_id=user_id,
            space_id=space_id,
            counter=rag_drive_sync_files_total,
        )
    except SourceLeaseLost:
        raise
    except Exception:
        if is_native_source_worker():
            raise
        rag_drive_sync_files_total.labels(result="failed").inc()
        logger.exception("rag_drive_sync_file_error", file_id=file_id)
        return IngestResult("failed")


async def remove_drive_document(
    db: AsyncSession,
    *,
    space_id: UUID,
    source_id: UUID,
    user_id: UUID,
    file_id: str,
) -> bool:
    """Delete the document (chunks, stored file) a Drive file produced, if any.

    Returns:
        True when a document was removed.
    """
    try:
        doc = await RAGDocumentRepository(db).get_by_drive_file_id(space_id, file_id)
        if not doc or doc.drive_source_id != source_id:
            return False
        await discard_document(db, doc, user_id=user_id, space_id=space_id)
        rag_drive_sync_files_total.labels(result="deleted").inc()
        return True
    except SourceLeaseLost:
        raise
    except Exception:
        logger.exception("rag_drive_sync_delete_error", file_id=file_id)
        raise

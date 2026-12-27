"""
RAG Spaces SQLAlchemy models.

Defines the data model for user knowledge spaces, uploaded documents,
and vector-indexed chunks for retrieval-augmented generation.

Tables:
    - rag_spaces: User-owned knowledge spaces with name/description
    - rag_documents: Uploaded documents within spaces (lifecycle tracked)
    - rag_chunks: Vector-indexed text chunks for similarity search (pgvector)

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

import uuid
from datetime import datetime
from enum import StrEnum

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.constants import RAG_JOB_WORKER_ID_MAX_LENGTH
from src.infrastructure.database.consent_witness import DERIVED_FROM_ROW
from src.infrastructure.database.models import BaseModel

# --- Domain constants (str, not Enum — avoids _CHECKPOINT_ALLOWED_MODULES registration) ---


class RAGDriveSyncStatus:
    """Sync status values for Drive folder sources."""

    IDLE = "idle"
    SYNCING = "syncing"
    COMPLETED = "completed"
    ERROR = "error"


# One sync lifecycle for every synced source (Drive folder, Gmail label —
# ADR-262): the durable-job reaper reasons about SYNCING + lease the same way.
RAGSourceSyncStatus = RAGDriveSyncStatus


class RAGDocumentSourceType:
    """Source type for RAG documents."""

    UPLOAD = "upload"
    DRIVE = "drive"
    # Minutes written by the meetings domain (ADR-258): the file is a Markdown
    # rendering the domain owns; the space UI links to the meeting, not to a
    # download, and deleting the row only unlinks the meeting (FK SET NULL).
    MEETING = "meeting"
    # A Gmail thread carrying an opted-in label (ADR-262): rendered as Markdown
    # by the mail source; it follows the label — removing the label removes it.
    MAIL = "mail"
    # A kept answer (ADR-282 bookmark) projected into the per-account « Kept
    # answers » space (2026-09-16 design, part A): the bookmark is the record,
    # the document its projection — neither movable nor deletable by hand.
    BOOKMARK = "bookmark"


class RAGDocumentStatus:
    """Lifecycle status values for RAG documents.

    Durable-job lifecycle (audit F001): ``PENDING`` (created, not yet claimed by
    a worker) → ``PROCESSING`` (claimed, lease held) → ``READY`` | ``ERROR``.
    ``REINDEXING`` is legacy-only: the durable reindex flow requeues documents
    to ``PENDING`` instead; the value is kept so rows stranded by the
    pre-durable flow remain valid and reaper-recoverable.
    """

    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"
    REINDEXING = "reindexing"


class RAGDocumentErrorCode(StrEnum):
    """Why a document could not be indexed — a closed vocabulary, translated at display.

    ``error_message`` keeps the technical detail (an exception's text, the chunk
    counts); the code is what the person is told, in their language. A document
    whose words are pictures is read by OCR since 2026-11-26
    (``document_reading``); what OCR could not do is named for what it is, never
    « no text », which would blame the file for a limit of the product (ADR-184).
    """

    FILE_MISSING = "file_missing"
    EXTRACTION_FAILED = "extraction_failed"
    # A zipped document that declares more, once unzipped, than the space reads (2026-11-14).
    INFLATES_TOO_FAR = "inflates_too_far"
    # Written before OCR existed (until 2026-11-26) and never again: the rows that carry it
    # are scans added back then, told to add the file again to have it read.
    SCANNED_PDF_NO_TEXT_LAYER = "scanned_pdf_no_text_layer"
    # Its words are pictures, and reading pictures is switched off (DOCUMENT_OCR_ENABLED).
    OCR_DISABLED = "ocr_disabled"
    # More pages of pictures than one document may send to OCR (DOCUMENT_OCR_MAX_PAGES).
    OCR_TOO_MANY_PAGES = "ocr_too_many_pages"
    # OCR answered for no page: every answer was cut at its budget, declined or empty.
    OCR_UNREADABLE = "ocr_unreadable"
    NO_TEXT_CONTENT = "no_text_content"
    NO_CHUNKS = "no_chunks"
    TOO_MANY_CHUNKS = "too_many_chunks"
    # The durable job's dead letter: a transient failure (an embedding call, a
    # database error) repeated up to the retry bound, never a fault of the file.
    RETRIES_EXHAUSTED = "retries_exhausted"


def is_terminal_document_status(status: str) -> bool:
    """True when a document's work has finished (successfully or not).

    ``PENDING``/``PROCESSING``/``REINDEXING`` are in-progress (non-terminal);
    only ``READY`` and ``ERROR`` are terminal. Recovery logic uses this to
    decide what is still owed work.
    """
    return status in (RAGDocumentStatus.READY, RAGDocumentStatus.ERROR)


class RAGSpace(BaseModel):
    """
    User-owned knowledge space for RAG document management.

    A space groups related documents under a name and description.
    Users can activate/deactivate spaces to control which documents
    enrich the AI assistant's responses.

    Security:
        - All queries filter by user_id for strict isolation
        - Space names are unique per user (UniqueConstraint)
    """

    __tablename__ = "rag_spaces"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        comment="NULL for system spaces (not owned by any user)",
    )

    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    is_system: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        comment="System spaces are built-in (FAQ, etc.) and cannot be modified by users",
    )

    is_favorite: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
        comment="Owner's display preference, independent of retrieval activation",
    )

    kind: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        default=None,
        comment=(
            "Role of a space another domain manages by identity rather than by name "
            "('meetings', ADR-258). NULL for every space the user created. The "
            "user may still rename it; the owning domain finds it by kind. Unique "
            "per (user_id, kind) — partial index managed in Alembic."
        ),
    )

    content_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
        comment="SHA-256 hash of source content for staleness detection",
    )

    serving_embedding_model: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        default=None,
        comment=(
            "Legacy serving-model pin for an unfinished pre-migration rebuild. "
            "New rebuilds use embedding_rebuild; otherwise readers resolve the "
            "complete identities actually stored and filter every query to one identity."
        ),
    )

    embedding_rebuild: Mapped[dict[str, object] | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
        default=None,
        comment="Durable rebuild attempt, complete target and still-serving generation identities",
    )

    system_index_lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="System index owner's renewable deadline; owner token is embedding_rebuild.id",
    )

    # Relationships
    documents: Mapped[list[RAGDocument]] = relationship(
        "RAGDocument",
        back_populates="space",
        cascade="all, delete-orphan",
        lazy="noload",
    )

    drive_sources: Mapped[list[RAGDriveSource]] = relationship(
        "RAGDriveSource",
        back_populates="space",
        cascade="all, delete-orphan",
        lazy="noload",
    )

    mail_sources: Mapped[list[RAGMailSource]] = relationship(
        "RAGMailSource",
        back_populates="space",
        cascade="all, delete-orphan",
        lazy="noload",
    )

    __table_args__ = (
        Index("ix_rag_spaces_user_id_is_active", "user_id", "is_active"),
        Index("ix_rag_spaces_is_system", "is_system"),
        # Partial unique indexes are managed in Alembic migration (PostgreSQL-specific)
        # - uq_rag_spaces_user_name: UNIQUE(user_id, name) WHERE user_id IS NOT NULL
        # - uq_rag_spaces_system_name: UNIQUE(name) WHERE is_system = true
        # - uq_rag_spaces_user_kind: UNIQUE(user_id, kind) WHERE kind IS NOT NULL (ADR-258)
    )


class RAGDriveSource(BaseModel):
    """A folder of a drive linked to a RAG space for automatic sync.

    Tracks a folder that is continuously synced into the parent RAG space.
    New / updated files are detected through its drive's API and ingested
    through the standard RAG document pipeline.

    Attributes:
        space_id: Parent RAG space.
        user_id: Owning user (denormalized for direct access checks).
        provider: The drive it lives on (a ``ConnectorType`` value): its id means
            nothing on another, and it waits while that drive is not connected.
        folder_id: The folder's ID on that drive.
        folder_name: Human-readable folder name (display only).
        sync_status: Current sync lifecycle state (idle/syncing/completed/error).
        last_sync_at: Timestamp of the last successful sync.
        file_count: Total files detected in the folder.
        synced_file_count: Files successfully ingested so far.
        error_message: Last error message (if sync_status == error).
    """

    __tablename__ = "rag_drive_sources"

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rag_spaces.id", ondelete="CASCADE"),
        nullable=False,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    provider: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="google_drive",
        server_default="google_drive",
        comment="The drive this folder lives on: a ConnectorType value.",
    )

    folder_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    folder_name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    sync_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RAGDriveSyncStatus.IDLE,
    )

    last_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    file_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    synced_file_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
    )

    # The folders of the linked TREE — the root first, then every sub-folder
    # the last full synchronisation walked. A Drive push names a file's
    # parent, and a parent that is a sub-folder must route to this source;
    # empty until the first walk (the root alone routes then). Reassigned as
    # a NEW list on every write — a JSONB column is never mutated in place.
    folder_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
        server_default="[]",
        comment=(
            "Drive folder ids of the linked tree (root first) as of the last walk; "
            "the set a push change is routed on. Empty before the first walk."
        ),
    )

    # --- Durable-job fields (audit F001): lease/heartbeat/bounded-retry ---
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    worker_id: Mapped[str | None] = mapped_column(
        String(RAG_JOB_WORKER_ID_MAX_LENGTH),
        nullable=True,
        default=None,
    )

    # Relationships
    space: Mapped[RAGSpace] = relationship(
        "RAGSpace",
        back_populates="drive_sources",
    )

    documents: Mapped[list[RAGDocument]] = relationship(
        "RAGDocument",
        back_populates="drive_source",
        lazy="noload",
    )

    __table_args__ = (
        Index("ix_rag_drive_sources_space_id", "space_id"),
        Index("ix_rag_drive_sources_user_id", "user_id"),
        Index(
            "uq_rag_drive_sources_space_folder",
            "space_id",
            "folder_id",
            unique=True,
        ),
        # Durable-job reaper scan (audit F001).
        Index("ix_rag_drive_sources_status_lease", "sync_status", "lease_expires_at"),
    )


class RAGMailSource(BaseModel):
    """Gmail label linked to a RAG space (ADR-262): its threads become documents.

    The opt-in is the label: the user applies it in Gmail, and only the threads
    carrying it are rendered and indexed; removing the label removes the
    document. The full sync lists the label's threads; the incremental path
    reads Gmail's history from ``last_history_id`` when a push notification
    arrives (ADR-261). Same durable-job fields as ``RAGDriveSource`` so the
    reaper recovers a crashed sync the same way.

    Attributes:
        space_id: Parent RAG space.
        user_id: Owning user (denormalized for direct access checks).
        label_id: Gmail label id (``Label_123…`` or a system label).
        label_name: Human-readable label name (display only).
        sync_status: Current sync lifecycle state (idle/syncing/completed/error).
        last_sync_at: Timestamp of the last successful sync.
        thread_count: Threads seen under the label by the last full sync.
        synced_thread_count: Threads whose document is indexed.
        last_history_id: Gmail history id the incremental path resumes from.
        error_message: Last error message (if sync_status == error).
    """

    __tablename__ = "rag_mail_sources"

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rag_spaces.id", ondelete="CASCADE"),
        nullable=False,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    label_id: Mapped[str] = mapped_column(String(255), nullable=False)

    label_name: Mapped[str] = mapped_column(String(500), nullable=False)

    sync_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RAGSourceSyncStatus.IDLE,
    )

    last_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    thread_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    synced_thread_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    last_history_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
        default=None,
        comment="Gmail history id the incremental path resumes from (ADR-262)",
    )

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)

    # --- Durable-job fields (audit F001): lease/heartbeat/bounded-retry ---
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    worker_id: Mapped[str | None] = mapped_column(
        String(RAG_JOB_WORKER_ID_MAX_LENGTH), nullable=True, default=None
    )

    # Relationships
    space: Mapped[RAGSpace] = relationship("RAGSpace", back_populates="mail_sources")

    documents: Mapped[list[RAGDocument]] = relationship(
        "RAGDocument",
        back_populates="mail_source",
        lazy="noload",
    )

    __table_args__ = (
        Index("ix_rag_mail_sources_space_id", "space_id"),
        Index("ix_rag_mail_sources_user_id", "user_id"),
        Index("uq_rag_mail_sources_space_label", "space_id", "label_id", unique=True),
        # Durable-job reaper scan (audit F001).
        Index("ix_rag_mail_sources_status_lease", "sync_status", "lease_expires_at"),
    )


class RAGDocument(BaseModel):
    """
    Uploaded document within a RAG space.

    Lifecycle (durable jobs, audit F001):
        pending → processing (atomic claim: lease + worker_id + attempt)
        processing → ready (after chunking + embedding, atomic chunk swap)
        processing → error/pending (failure: dead-letter or bounded retry)
        ready/error → pending (admin reindex requeues durably; the claim
            pipeline re-embeds with the new model)

    Security:
        - Files stored as UUID-based filenames (anti-traversal)
        - Physical directory segmentation by user_id/space_id
        - user_id denormalized for direct ownership checks
    """

    __tablename__ = "rag_documents"

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rag_spaces.id", ondelete="CASCADE"),
        nullable=False,
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        comment="NULL for system space documents",
    )

    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="UUID-based stored filename (anti-path-traversal)",
    )

    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Original filename for display only",
    )

    file_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    content_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RAGDocumentStatus.PROCESSING,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
    )

    # Why the indexing failed (``RAGDocumentErrorCode``), beside the technical
    # message; NULL when not in error or when the failure predates the vocabulary.
    error_code: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
        comment=(
            "Why the indexing failed, as a closed vocabulary (RAGDocumentErrorCode) the "
            "frontend translates; NULL when the document is not in error or the failure "
            "predates it."
        ),
    )

    chunk_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    embedding_model: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        default=None,
        comment="Embedding model used for indexing (mismatch detection)",
    )

    embedding_rebuild_id: Mapped[uuid.UUID | None] = mapped_column(
        nullable=True,
        default=None,
        comment="Exact space rebuild attempt completed by the published vectors",
    )

    embedding_tokens: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Total tokens consumed for embedding this document",
    )

    embedding_cost_eur: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        comment="Total embedding cost in EUR for this document",
    )

    # What reading the document's pictures by OCR read and cost (owner request 2026-11-26),
    # shown beside the embedding's; reused passages keep the figures of the read that made them.
    ocr_pages: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Pages (or embedded pictures) of this document read by OCR",
    )

    ocr_unread_pages: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Pages of pictures left unread (a call failed, an answer was cut, OCR off)",
    )

    ocr_tokens: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Tokens billed to read this document's pictures by OCR",
    )

    ocr_cost_eur: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        server_default="0",
        comment="Cost in EUR of reading this document's pictures by OCR",
    )

    # Drive sync columns
    source_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RAGDocumentSourceType.UPLOAD,
    )

    drive_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rag_drive_sources.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    drive_file_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
    )

    drive_modified_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    # Mail source columns (ADR-262): the thread this document renders.
    mail_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rag_mail_sources.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    mail_thread_id: Mapped[str | None] = mapped_column(String(255), nullable=True, default=None)

    mail_last_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        comment="Newest message of the rendered thread (change detection)",
    )

    # --- Durable-job fields (audit F001): lease/heartbeat/bounded-retry ---
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    worker_id: Mapped[str | None] = mapped_column(
        String(RAG_JOB_WORKER_ID_MAX_LENGTH),
        nullable=True,
        default=None,
    )

    # Relationships
    space: Mapped[RAGSpace] = relationship(
        "RAGSpace",
        back_populates="documents",
    )

    drive_source: Mapped[RAGDriveSource | None] = relationship(
        "RAGDriveSource",
        back_populates="documents",
    )

    mail_source: Mapped[RAGMailSource | None] = relationship(
        "RAGMailSource",
        back_populates="documents",
    )

    chunks: Mapped[list[RAGChunk]] = relationship(
        "RAGChunk",
        back_populates="document",
        cascade="all, delete-orphan",
        lazy="noload",
    )

    __table_args__ = (
        Index("ix_rag_documents_space_id_status", "space_id", "status"),
        Index("ix_rag_documents_user_id", "user_id"),
        Index("ix_rag_documents_drive_source_id", "drive_source_id"),
        Index("ix_rag_documents_drive_file_id", "drive_file_id"),
        Index("ix_rag_documents_mail_source_id", "mail_source_id"),
        Index("ix_rag_documents_mail_thread_id", "mail_thread_id"),
        # Durable-job reaper scan (audit F001).
        Index("ix_rag_documents_status_lease", "status", "lease_expires_at"),
    )


class RAGChunk(BaseModel):
    """
    Vector-indexed text chunk from a RAG document.

    Each chunk stores the raw text content alongside its embedding vector
    for cosine similarity search via pgvector. Denormalized fields (space_id,
    user_id) enable efficient multi-space queries without JOINs.

    The vector column retains full precision across different dimensions.
    Generation-qualified expression indexes never require destroying serving vectors.
    """

    __tablename__ = "rag_chunks"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rag_documents.id", ondelete="CASCADE"),
        nullable=False,
    )

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rag_spaces.id", ondelete="CASCADE"),
        nullable=False,
        comment="Denormalized for query performance (avoid JOIN)",
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        comment="Denormalized for user isolation (avoid JOIN). NULL for system chunks.",
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    embedding: Mapped[list[float]] = mapped_column(
        Vector(),
        nullable=False,
    )

    embedding_model: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Embedding model that produced this vector",
    )

    metadata_: Mapped[dict | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
        default=None,
        comment="Extra metadata: original_filename, space_name, page_number, etc.",
    )

    # The passage's words, as the application's tokenizer reads them
    # (rag_spaces/lexical_terms.py): PostgreSQL stores and matches them, never
    # parses them. NULL is « not yet written », which only a passage stored
    # before the column existed can be: the maintenance fills it. A passage
    # without a word holds the EMPTY vector (ADR-242 amendment 2026-12-21).
    # Derived from ``content``: a consent's witness leaves it out.
    lexemes: Mapped[str | None] = mapped_column(
        TSVECTOR,
        nullable=True,
        default=None,
        comment="Words of the passage for the lexical road, from the application's tokenizer",
        info={DERIVED_FROM_ROW: True},
    )

    # Relationships
    document: Mapped[RAGDocument] = relationship(
        "RAGDocument",
        back_populates="chunks",
    )

    __table_args__ = (
        Index("ix_rag_chunks_document_id", "document_id"),
        Index("ix_rag_chunks_space_id", "space_id"),
        Index("ix_rag_chunks_user_id_space_id", "user_id", "space_id"),
        Index(
            "ix_rag_chunks_generation", "space_id", "embedding_model", func.vector_dims(embedding)
        ),
        Index("ix_rag_chunks_lexemes", lexemes, postgresql_using="gin"),
        # What the maintenance fill reads, ordered by id; empty once filled.
        Index("ix_rag_chunks_lexemes_pending", "id", postgresql_where=lexemes.is_(None)),
    )

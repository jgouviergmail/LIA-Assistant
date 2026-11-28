"""
Pydantic schemas for RAG Spaces API.

Defines request/response models for spaces, documents, and related operations.

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool

from src.core.constants import DISPLAY_SEARCH_MAX_LENGTH, RAG_SPACES_BULK_MAX


def _trim_space_name(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


# ============================================================================
# Space Schemas
# ============================================================================


class RAGSpaceCreate(BaseModel):
    """Create a new RAG space."""

    name: Annotated[str, BeforeValidator(_trim_space_name)] = Field(
        min_length=2,
        max_length=200,
        description="Space name (unique per user)",
    )
    description: str | None = Field(
        None,
        max_length=2000,
        description="Optional space description",
    )


class RAGSpaceUpdate(BaseModel):
    """Update an existing RAG space (partial update)."""

    name: Annotated[str | None, BeforeValidator(_trim_space_name)] = Field(
        None,
        min_length=2,
        max_length=200,
        description="Updated space name",
    )
    description: str | None = Field(
        None,
        max_length=2000,
        description="Updated space description",
    )
    is_favorite: StrictBool | None = Field(
        default=None, description="Whether the owner keeps this space among favorites"
    )


class RAGSpaceResponse(BaseModel):
    """Space data for API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    is_active: bool
    is_favorite: bool = Field(default=False, description="Owner's favorite display preference")
    kind: str | None = Field(
        default=None,
        description=(
            "Role of a space another domain manages by identity ('meetings', "
            "'bookmarks'); None for a space the person created. A managed space "
            "is drawn as such and cannot be deleted by hand."
        ),
    )
    document_count: int = Field(default=0, description="Total number of documents")
    total_size: int = Field(default=0, description="Total file size in bytes")
    ready_document_count: int = Field(default=0, description="Number of documents ready for search")
    created_at: datetime
    updated_at: datetime


class RAGSpaceDetailResponse(RAGSpaceResponse):
    """Detailed space response with documents and Drive sources."""

    documents: list[RAGDocumentResponse] = Field(default_factory=list)
    drive_sources: list[RAGDriveSourceResponse] = Field(default_factory=list)
    mail_sources: list[RAGMailSourceResponse] = Field(
        default_factory=list, description="Gmail labels linked to the space (ADR-262)."
    )
    active_drive: str | None = Field(
        default=None,
        description="The drive the account has connected: a folder of another one waits.",
    )


class RAGSpaceListResponse(BaseModel):
    """Paginated list of spaces."""

    spaces: list[RAGSpaceResponse]
    total: int


class RAGSpaceListQuery(BaseModel):
    """Literal display-text filtering over every file state, with a stable ordering."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    q: str = Field(
        default="",
        max_length=DISPLAY_SEARCH_MAX_LENGTH,
        description="Literal display-text substring",
    )
    field: Literal["name", "filename"] = Field(default="name", description="Metadata to search")
    sort: Literal["name", "recent", "files", "active"] = Field(
        default="name", description="Name, newest creation, file count, or active then name"
    )


# ============================================================================
# Document Schemas
# ============================================================================


class RAGDocumentResponse(BaseModel):
    """Document data for API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    file_size: int
    content_type: str
    status: str
    error_message: str | None
    error_code: str | None = Field(
        None, description="Why the indexing failed (RAGDocumentErrorCode), translated at display."
    )
    chunk_count: int
    embedding_model: str | None
    embedding_tokens: int = 0
    embedding_cost_eur: float = 0.0
    ocr_pages: int = Field(
        default=0,
        description="Pages (or embedded pictures) read by OCR (owner request 2026-11-26).",
    )
    ocr_unread_pages: int = Field(
        default=0,
        description="Pages of pictures left unread: a call failed, an answer was cut, OCR off.",
    )
    ocr_tokens: int = Field(default=0, description="Tokens billed to read the pictures by OCR.")
    ocr_cost_eur: float = Field(default=0.0, description="Cost in EUR of reading the pictures.")
    source_type: str = "upload"
    drive_file_id: str | None = None
    mail_thread_id: str | None = Field(
        default=None, description="Gmail thread this document renders (ADR-262)."
    )
    created_at: datetime
    original_available: bool | None = Field(
        default=None,
        description=(
            "Whether the stored original is still there (ADR-395): false, the document "
            "is still searched but can no longer be downloaded, attached or moved with "
            "its file; None, this answer did not look."
        ),
    )


class RAGDocumentStatusResponse(BaseModel):
    """Document processing status response."""

    id: UUID
    status: str
    error_message: str | None
    error_code: str | None = Field(
        None, description="Why the indexing failed (RAGDocumentErrorCode), translated at display."
    )
    chunk_count: int


# ============================================================================
# Document batch operations (ADR-259)
# ============================================================================


class RAGDocumentIdsRequest(BaseModel):
    """A set of documents of one space to act on together."""

    ids: list[UUID] = Field(
        ...,
        min_length=1,
        max_length=RAG_SPACES_BULK_MAX,
        description="Documents of the space; duplicates are ignored.",
    )


class RAGDocumentMoveRequest(RAGDocumentIdsRequest):
    """Move documents to another space of the same user."""

    target_space_id: UUID = Field(..., description="The space to move the documents into.")


class RAGBatchSkipped(BaseModel):
    """One id a batch left untouched, with the stable reason the UI localizes."""

    id: UUID = Field(..., description="The document that was skipped.")
    code: str = Field(..., description="Why (same_space, document_busy, delete_failed…).")


class RAGDocumentBatchResponse(BaseModel):
    """What a batch did: the ids it handled and the ones it skipped."""

    done: list[UUID] = Field(default_factory=list, description="Ids handled in order.")
    skipped: list[RAGBatchSkipped] = Field(default_factory=list, description="Ids left untouched.")


# ============================================================================
# Toggle Schema
# ============================================================================


class RAGSpaceToggleResponse(BaseModel):
    """Response after toggling space activation."""

    id: UUID
    is_active: bool


# ============================================================================
# Reindex Schemas
# ============================================================================


class RAGReindexResponse(BaseModel):
    """Response after triggering reindexation."""

    message: str = Field(description="Technical summary of the accepted rebuild request")
    total_documents: int = Field(description="Exact number of documents selected at request time")
    model_from: str | None = Field(
        description="The previous model, or None for a heterogeneous set"
    )
    model_to: str = Field(description="The requested embedding model")
    completed: bool | None = Field(
        default=None,
        description="Explicit completion observed by an inline runner; background requests leave this unset",
    )


class RAGReindexStatusResponse(BaseModel):
    """Status of an ongoing reindexation."""

    in_progress: bool
    started_at: str | None = None
    model_from: str | None = None
    model_to: str | None = None
    total_documents: int = 0
    processed_documents: int = 0
    failed_documents: int = 0


# ============================================================================
# Lost originals (ADR-395 §7)
# ============================================================================


class LostOriginalsSurveyResponse(BaseModel):
    """The personal documents whose stored original is gone, and how they come back."""

    checked: int = Field(description="Personal documents examined")
    lost_by_source: dict[str, int] = Field(
        description="Lost originals per source type (upload, drive, mail, meeting, bookmark)"
    )
    accounts: int = Field(description="Accounts owning at least one lost original")
    restorable: int = Field(description="Lost originals a source or a record can bring back")
    left_to_person: int = Field(
        description="Lost originals only their owner can add again (uploads, unlinked copies)"
    )
    running: bool = Field(description="Whether a restoration is running")


class LostOriginalsRestorationResponse(BaseModel):
    """What a started restoration will attempt; the next survey says what came back."""

    from_sources: int = Field(
        description="Lost originals asked again, by id, of the Drive or Gmail source holding them"
    )
    from_records: int = Field(
        description="Renderings (minutes, kept answers) written again from their record"
    )
    left_to_person: int = Field(description="Lost originals only their owner can add again")


# ============================================================================
# Drive Source Schemas
# ============================================================================


class RAGDriveSourceCreate(BaseModel):
    """Request body to link a folder of the connected drive to a RAG space."""

    # A Drive id is an opaque token; the shape keeps a path fragment out of
    # the ``/files/{id}`` request the link builds from it.
    folder_id: str = Field(max_length=255, pattern=r"^[A-Za-z0-9_-]+$")
    folder_name: str = Field(max_length=500)


class RAGDriveSourceResponse(BaseModel):
    """Drive source data for API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str = Field(description="The drive this folder lives on: a connector type")
    folder_id: str
    folder_name: str
    sync_status: str
    last_sync_at: datetime | None
    file_count: int
    synced_file_count: int
    error_message: str | None
    created_at: datetime


class RAGDriveSyncStatusResponse(BaseModel):
    """Sync status for a Drive source."""

    sync_status: str
    last_sync_at: datetime | None
    file_count: int
    synced_file_count: int
    error_message: str | None


class RAGDrivePreflightResponse(BaseModel):
    """What a synchronisation would index, counted by the code that indexes.

    Every figure is exact for the walk that produced it; ``truncated`` says
    a bound cut the walk, which makes every count a floor. The threshold and
    the bounds are published because they are enforced (ADR-184).
    """

    model_config = ConfigDict(from_attributes=True)

    total_files: int = Field(description="Files found in the tree (folders excluded).")
    unsupported: int = Field(description="Files whose type the pipeline cannot read.")
    unchanged: int = Field(description="Files already indexed and current.")
    modified: int = Field(description="Files indexed but changed on Drive since.")
    new: int = Field(description="Supported files never indexed.")
    over_capacity: int = Field(description="New files the space's document cap leaves out.")
    to_index: int = Field(
        description="Files the synchronisation would write (modified + new within capacity)."
    )
    folders: int = Field(description="Folders walked, the root included.")
    unreadable_folders: int = Field(description="Sub-folders the account could not list.")
    truncated: bool = Field(description="A bound stopped the walk: the counts are floors.")
    threshold: int = Field(description="Files past which a confirmation is asked.")
    max_files: int = Field(description="The walk's file bound.")
    max_folders: int = Field(description="The walk's folder bound.")
    requires_confirmation: bool = Field(description="``to_index`` exceeds the threshold.")


# ============================================================================
# Mail source schemas (ADR-262)
# ============================================================================


class RAGMailSourceCreate(BaseModel):
    """Request body to link a Gmail label to a RAG space."""

    label_id: str = Field(max_length=255, description="Gmail label id (e.g. Label_123).")
    label_name: str = Field(max_length=500, description="Display name of the label.")


class RAGMailSourceResponse(BaseModel):
    """Mail source data for API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    label_id: str = Field(description="Gmail label id.")
    label_name: str = Field(description="Display name of the label.")
    sync_status: str = Field(description="idle | syncing | completed | error.")
    last_sync_at: datetime | None = Field(description="Last successful sync.")
    thread_count: int = Field(description="Threads under the label at the last full sync.")
    synced_thread_count: int = Field(description="Threads whose document is indexed.")
    error_message: str | None = Field(description="Last error, when sync_status is error.")
    created_at: datetime


class RAGMailSyncStatusResponse(BaseModel):
    """Sync status for a mail source."""

    sync_status: str = Field(description="idle | syncing | completed | error.")
    last_sync_at: datetime | None = Field(description="Last successful sync.")
    thread_count: int = Field(description="Threads under the label at the last full sync.")
    synced_thread_count: int = Field(description="Threads whose document is indexed.")
    error_message: str | None = Field(description="Last error, when sync_status is error.")


class GmailLabelResponse(BaseModel):
    """One Gmail label the user may link (the picker's rows)."""

    id: str = Field(description="Gmail label id.")
    name: str = Field(description="Display name.")


# ============================================================================
# System Space Schemas
# ============================================================================


class SystemSpaceResponse(BaseModel):
    """System space data for admin API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    is_active: bool
    is_system: bool = Field(default=True, description="Always true for system spaces")
    content_hash: str | None = Field(default=None, description="SHA-256 hash of source content")
    document_count: int = Field(default=0, description="Total number of documents")
    chunk_count: int = Field(default=0, description="Total number of indexed chunks")
    created_at: datetime
    updated_at: datetime


class SystemSpaceListResponse(BaseModel):
    """List of system spaces for admin API."""

    spaces: list[SystemSpaceResponse]
    total: int


class SystemSpaceReindexResponse(BaseModel):
    """Response after triggering system space reindexation."""

    message: str
    space_name: str
    status: Literal["success", "skipped"] = Field(
        description=(
            "Whether the corpus was rebuilt or was already current. Machine "
            "readable on purpose: a caller cannot tell the two apart from "
            "chunks_created alone without assuming a rebuild always writes at "
            "least one chunk, and the admin UI used to report both as a success."
        )
    )
    chunks_created: int = Field(description="Number of chunks created during indexation")
    content_hash: str = Field(description="SHA-256 hash of indexed content")


class SystemSpaceStalenessResponse(BaseModel):
    """Staleness check result for a system space."""

    space_name: str
    is_stale: bool
    stored_hash: str | None = Field(description="Hash stored in database from last indexation")
    current_hash: str = Field(description="Hash computed from current source files")

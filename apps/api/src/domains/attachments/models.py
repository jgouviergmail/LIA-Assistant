"""
Attachment SQLAlchemy model.

Stores metadata for uploaded files (images, PDF documents).
Files are stored on disk; this model tracks ownership, MIME type,
storage path, and lifecycle status.

Phase: evolution F4 — File Attachments & Vision Analysis
Created: 2026-03-09
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

# --- Domain constants (str, not Enum — avoids _CHECKPOINT_ALLOWED_MODULES registration) ---
from src.core.attachment_lifecycle import AttachmentStatus as AttachmentStatus
from src.core.constants import ATTACHMENTS_FILENAME_MAX_CHARS
from src.infrastructure.database.models import BaseModel, liveness_attested_column


class AttachmentContentType:
    """Content category values for attachments."""

    IMAGE = "image"
    DOCUMENT = "document"


class AttachmentOrigin(str, enum.Enum):
    """Who produced a file (ADR-279).

    Every file the assistant produced used to be stored indistinguishably from
    something the person uploaded, so nothing could list them and a conversation
    reset deleted the lot. Naming the producer is what gives the person a
    gallery — and what lets the reset remove ONLY what they put in.

    A ``str`` enum so the column keeps a readable value and a raw string from a
    query compares equal to a member.
    """

    #: What the person attached themselves. The only origin a conversation
    #: reset removes.
    UPLOAD = "upload"
    #: ``generate_image`` / ``edit_image``.
    GENERATED_IMAGE = "generated_image"
    #: ``generate_document`` (ADR-226).
    GENERATED_DOCUMENT = "generated_document"
    #: The last frame of a browser run, kept for its card.
    BROWSER_SCREENSHOT = "browser_screenshot"


class Attachment(BaseModel):
    """
    Uploaded file attachment linked to a user.

    Lifecycle:
        uploaded → ready (after validation + optional text extraction)
        ready → deleting (retirement commits before physical removal)
        uploaded → deleting (joined failed writer or explicitly stopped worker)
        deleting → removed (only after explicit file-removal success)

    Security:
        - Files stored as UUID-based filenames (anti-traversal)
        - Physical directory segmentation by user_id
        - All access paths verify user_id ownership
    """

    __tablename__ = "attachments"

    # Foreign key to user (cascade delete when user is removed)
    # Note: standalone index omitted — covered by composite ix_attachments_user_id_created_at
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Original filename (for display only, never used in file paths)
    original_filename: Mapped[str] = mapped_column(
        String(ATTACHMENTS_FILENAME_MAX_CHARS),
        nullable=False,
    )

    # UUID-based stored filename (anti-path-traversal)
    stored_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # MIME type (validated by magic bytes, not extension)
    mime_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # File size in bytes
    file_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Relative path from ATTACHMENTS_STORAGE_PATH
    file_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    # Content category: "image" or "document"
    content_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # Who produced this file (ADR-279). NOT NULL with a default so every row
    # answers the question, the pre-existing ones included.
    origin: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=AttachmentOrigin.UPLOAD.value,
        server_default=AttachmentOrigin.UPLOAD.value,
        comment=(
            "Who produced the file: upload | generated_image | "
            "generated_document | browser_screenshot (ADR-279). A conversation "
            "reset removes uploads alone."
        ),
    )

    # What the file is CALLED for a person, when its producer knew (the prompt
    # of an image, the page a screenshot shows). NULL falls back to
    # `original_filename`, which is all an upload ever has.
    title: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        default=None,
        comment="Human-meaningful name of a generated file; NULL = use original_filename.",
    )

    # Who handed it over, for an image a connection shared (ADR-316): the
    # recipient's copy is filed like one they generated, and this line is what
    # the gallery says about where it came from. A snapshot at share time —
    # never a source of truth on who that person is (the share ledger is) —
    # and it lives no longer than the copy.
    # As wide as ``users.full_name``, the value it snapshots: narrower, a
    # long-named account's share failed at the INSERT.
    shared_by_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
        comment="Display name of the connection who shared this image (ADR-316); NULL otherwise.",
    )

    # Where it was produced — a POINTER, never a copy, and SET NULL so a
    # deleted conversation leaves the file listed rather than orphaning it.
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    # Extracted text from PDF (None for images)
    extracted_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
    )

    # Lifecycle status: AttachmentStatus.UPLOADED → READY → EXPIRED
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=AttachmentStatus.UPLOADED,
        index=True,
    )

    # When the cleanup removes the file (the TTL). NULL means the person KEPT
    # it from the gallery (ADR-319): one column answers « when does this go? »,
    # so a kept file cannot also carry a deadline that says otherwise. Only a
    # file LIA produced may be kept — an upload always goes (CHECK below).
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
        comment=(
            "When the cleanup removes the file; NULL = kept by the person "
            "(generated files only, ADR-319)."
        ),
    )

    # A retired file keeps its exact path until physical removal succeeds.
    deletion_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)

    # The file's own durable I/O owner. An unknown uploader never expires into
    # cleanup; deletion claims may be retried because their path is immutable.
    io_worker_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    io_owner_token: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    io_fence: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    io_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Whether the server saw the UPLOAD's writer boot holding its liveness lock when it
    # claimed the file; read only while the file is UPLOADED (ADR-378 amendment 2026-12-04).
    io_liveness_attested: Mapped[bool] = liveness_attested_column()

    # Native confirmed deletion keeps the exact file identity the person approved.
    # With check=True and digest=None, the file was absent: a later file is not it.
    deletion_check_identity: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    deletion_expected_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Composite index for user queries (ownership + chronological order)
    __table_args__ = (
        Index("ix_attachments_user_id_created_at", "user_id", "created_at"),
        # The gallery reads one origin family of one account, newest first.
        Index("ix_attachments_user_id_origin_created_at", "user_id", "origin", "created_at"),
        # Keeping is a gallery act, and the gallery lists what LIA produced: an
        # upload with no deadline would be a file no surface can ever remove.
        CheckConstraint(
            "expires_at IS NOT NULL OR origin <> 'upload'",
            name="ck_attachments_upload_expires",
        ),
        CheckConstraint(
            "status <> 'deleting' OR deletion_reason IS NOT NULL",
            name="ck_attachments_deletion_reason",
        ),
        CheckConstraint("io_fence >= 0", name="ck_attachments_io_fence"),
        Index("ix_attachments_io_worker", "io_worker_id"),
    )


class ConversationAttachmentUsage(BaseModel):
    """An accepted file use, independent of generation provenance or upload drafts."""

    __tablename__ = "conversation_attachment_usages"

    attachment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attachments.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    # The discussion's own revision is a BIGINT: the copy kept here has its range.
    conversation_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "attachment_id", "conversation_id", name="uq_conversation_attachment_usage"
        ),
        Index(
            "ix_conversation_attachment_usages_source", "conversation_id", "conversation_revision"
        ),
        CheckConstraint(
            "conversation_revision >= 0", name="ck_conversation_attachment_usage_revision"
        ),
    )

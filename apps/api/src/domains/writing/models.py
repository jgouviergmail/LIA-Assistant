"""Encrypted document heads, immutable revisions and durable idempotency receipts."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class WritingDocument(BaseModel):
    """An owner-visible head with a storage counter updated with every revision."""

    __tablename__ = "writing_documents"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    format: Mapped[str] = mapped_column(String(4))
    title_encrypted: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(BigInteger)
    stored_bytes: Mapped[int] = mapped_column(BigInteger)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    has_original: Mapped[bool] = mapped_column()
    original_encrypted: Mapped[str | None] = mapped_column(Text, deferred=True)

    __table_args__ = (
        CheckConstraint("format IN ('txt', 'md', 'docx')", name="ck_writing_documents_format"),
        CheckConstraint("revision > 0 AND stored_bytes > 0", name="ck_writing_documents_head"),
        CheckConstraint(
            "has_original = (original_encrypted IS NOT NULL)", name="ck_writing_original"
        ),
        Index("ix_writing_documents_owner_activity", "user_id", "archived_at", "updated_at", "id"),
    )


class WritingRevision(BaseModel):
    """A prior revision remains addressable after a subsequent edit or restore."""

    __tablename__ = "writing_revisions"
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("writing_documents.id", ondelete="CASCADE")
    )
    number: Mapped[int] = mapped_column(BigInteger)
    content_encrypted: Mapped[str] = mapped_column(Text, deferred=True)
    kind: Mapped[str] = mapped_column(String(16))
    archived: Mapped[bool] = mapped_column()
    restored_from: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        Index("uq_writing_revision_number", "document_id", "number", unique=True),
        CheckConstraint("number > 0", name="ck_writing_revisions_number"),
    )


class WritingReceipt(BaseModel):
    """Account-scoped replay identity survives removal of its private content."""

    __tablename__ = "writing_receipts"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    command_id: Mapped[UUID] = mapped_column()
    document_id: Mapped[UUID] = mapped_column()
    revision: Mapped[int] = mapped_column(BigInteger)
    fingerprint: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_writing_receipt_command", "user_id", "command_id", unique=True),
        Index("ix_writing_receipt_expiry", "user_id", "expires_at"),
    )


class WritingProposal(BaseModel):
    """An inert draft with an independent review decision."""

    __tablename__ = "writing_proposals"
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("writing_documents.id", ondelete="CASCADE")
    )
    revision: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(String(12))
    applied_revision: Mapped[int | None] = mapped_column(BigInteger)
    payload_encrypted: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "state IN ('pending', 'accepted', 'rejected')", name="ck_writing_proposal_state"
        ),
        CheckConstraint(
            "(state = 'accepted') = (applied_revision IS NOT NULL)",
            name="ck_writing_proposal_applied",
        ),
        Index("ix_writing_proposals_document_created", "document_id", "created_at", "id"),
    )


class WritingAssistJob(BaseModel):
    """A receipt and spend reservation survive removal of the associated prose."""

    __tablename__ = "writing_assist_jobs"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("writing_documents.id", ondelete="SET NULL"), index=True
    )
    command_id: Mapped[UUID] = mapped_column()
    fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(12))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cost_micros: Mapped[int] = mapped_column(BigInteger)
    error_code: Mapped[str | None] = mapped_column(String(48))
    # What the job produces: a proposal (``assist``), or a figure (``image``, ``chart``).
    kind: Mapped[str] = mapped_column(String(8), default="assist", server_default="assist")
    # The picture of a finished figure: a generated file, whose removal leaves the receipt.
    figure_attachment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(
            "state IN ('running', 'ready', 'failed', 'cancelled', 'unknown')",
            name="ck_writing_assist_state",
        ),
        CheckConstraint("kind IN ('assist', 'image', 'chart')", name="ck_writing_assist_kind"),
        CheckConstraint("cost_micros >= 0", name="ck_writing_assist_cost"),
        Index("uq_writing_assist_owner_command", "user_id", "command_id", unique=True),
        Index("ix_writing_assist_jobs_created_at", "created_at"),
        # A deleted file looks up the job that names it: the few figure rows, never the table.
        Index(
            "ix_writing_assist_jobs_figure",
            "figure_attachment_id",
            postgresql_where=text("figure_attachment_id IS NOT NULL"),
        ),
    )


class WritingExport(BaseModel):
    """One explicitly requested copy of one saved version."""

    __tablename__ = "writing_exports"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("writing_documents.id", ondelete="SET NULL"), index=True
    )
    revision: Mapped[int] = mapped_column(BigInteger)
    command_id: Mapped[UUID] = mapped_column()
    fingerprint: Mapped[str] = mapped_column(String(64))
    destination: Mapped[str] = mapped_column(String(12))
    state: Mapped[str] = mapped_column(String(12))
    remote_id: Mapped[str | None] = mapped_column(String(512))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "state IN ('running','saved','failed','unknown')", name="ck_writing_export_state"
        ),
        CheckConstraint(
            "destination IN ('knowledge','drive')", name="ck_writing_export_destination"
        ),
        Index("uq_writing_export_owner_command", "user_id", "command_id", unique=True),
    )

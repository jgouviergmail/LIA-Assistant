"""Durable ownership of RAG file effects, retained until their exact bytes are settled."""

from enum import StrEnum
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel, liveness_attested_column


class RAGFileStatus(StrEnum):
    """A candidate being written, a retired file, or one owned removal in progress."""

    WRITING = "writing"
    RETIRED = "retired"
    REMOVING = "removing"


class RAGFileKind(StrEnum):
    """An exact file or the explicitly deleted space's entire owned tree."""

    FILE = "file"
    SPACE = "space"


class RAGFileIntent(BaseModel):
    """No FK or timed takeover may discard an unresolved physical effect.

    These coordinates contain only server-issued identities and stored filenames.
    Account/space removal must not cascade them away before cleanup. The unique
    path prevents a new writer from reusing a location a stopped remover still owns.
    """

    __tablename__ = "rag_file_intents"

    user_id: Mapped[UUID] = mapped_column(nullable=False)
    space_id: Mapped[UUID] = mapped_column(nullable=False)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False, default=RAGFileKind.FILE)
    status: Mapped[str] = mapped_column(String, nullable=False)
    worker_id: Mapped[UUID | None] = mapped_column(nullable=True)
    owner_token: Mapped[UUID | None] = mapped_column(nullable=True)
    identity_digest: Mapped[str | None] = mapped_column(String, nullable=True)
    allow_unobserved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Whether the server saw the writing or removing boot holding its liveness lock when
    # it claimed the path; read only while that boot owns it (ADR-378 amendment 2026-12-04).
    liveness_attested: Mapped[bool] = liveness_attested_column()

    __table_args__ = (
        UniqueConstraint("user_id", "space_id", "filename", name="uq_rag_file_intent_path"),
        CheckConstraint("status IN ('writing', 'retired', 'removing')", name="ck_rag_file_status"),
        CheckConstraint(
            "(kind = 'file' AND filename <> '') OR "
            "(kind = 'space' AND filename = '' AND status <> 'writing')",
            name="ck_rag_file_kind",
        ),
        CheckConstraint(
            "(status = 'retired' AND worker_id IS NULL AND owner_token IS NULL) OR "
            "(status <> 'retired' AND worker_id IS NOT NULL AND owner_token IS NOT NULL)",
            name="ck_rag_file_owner",
        ),
        Index("ix_rag_file_intents_worker", "worker_id"),
        Index("ix_rag_file_intents_pending", "status", "created_at", "id"),
    )

"""Private attempt metadata, separately erasable encrypted words and replay receipts."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.core.training import TrainingModality
from src.domains.training.policy import Outcome, Phase
from src.domains.training.types import TrainingFeature
from src.infrastructure.database.models import BaseModel


class TrainingAttempt(BaseModel):
    """An exercise attempt without any ordinary conversation or learning target."""

    __tablename__ = "training_attempts"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    exercise_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    feature: Mapped[TrainingFeature] = mapped_column(
        String(32), nullable=False, default=TrainingFeature.THEATRE
    )
    # Content-free: the practised language decides which open session a new one
    # would compete with; the Theatre has none (ADR-396).
    practice_language: Mapped[str | None] = mapped_column(String(8))
    parent_attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("training_attempts.id", ondelete="SET NULL")
    )
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    modality: Mapped[TrainingModality] = mapped_column(
        String(16), nullable=False, default="written"
    )
    live_generation: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    live_revision: Mapped[int | None] = mapped_column(BigInteger)
    phase: Mapped[Phase] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[Outcome | None] = mapped_column(String(16))
    source_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    source_ticket_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="SET NULL"), index=True
    )
    source_digest: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_training_attempt_owner"),
        CheckConstraint("revision > 0", name="ck_training_revision"),
        CheckConstraint("modality IN ('written','live')", name="ck_training_modality"),
        CheckConstraint(
            "live_generation >= 0 AND (live_revision IS NULL OR live_revision > 0)",
            name="ck_training_live_generation",
        ),
        CheckConstraint(
            "source_kind IN ('none','volunteered','workboard_ticket')",
            name="ck_training_source_kind",
        ),
        CheckConstraint("expires_at > created_at", name="ck_training_lifetime"),
        CheckConstraint(
            "phase IN ('preparing','practising','paused','review','closed')",
            name="ck_training_phase",
        ),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('stopped','expired')", name="ck_training_outcome"
        ),
        CheckConstraint(
            "phase NOT IN ('practising','paused','review') OR started_at IS NOT NULL",
            name="ck_training_started",
        ),
        CheckConstraint(
            "feature = 'language' OR practice_language IS NULL",
            name="ck_training_practice_language",
        ),
        Index(
            "uq_training_practising_theatre",
            "user_id",
            unique=True,
            postgresql_where=text("feature = 'theatre' AND phase IN ('practising','paused')"),
        ),
        Index(
            "uq_training_practising_language",
            "user_id",
            "practice_language",
            unique=True,
            postgresql_where=text("feature = 'language' AND phase IN ('practising','paused')"),
        ),
    )


class TrainingPayload(BaseModel):
    """Transient encrypted words; no audio, automatic profile or hidden context."""

    __tablename__ = "training_payloads"

    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    content_encrypted: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "user_id"],
            ["training_attempts.id", "training_attempts.user_id"],
            ondelete="CASCADE",
            name="fk_training_payload_owner",
        ),
    )


class TrainingSavedOutcome(BaseModel):
    """An explicitly selected independent copy, never a hidden transcript or document."""

    __tablename__ = "training_saved_outcomes"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    feature: Mapped[TrainingFeature] = mapped_column(String(32), nullable=False)
    exercise_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    origin_attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("training_attempts.id", ondelete="SET NULL")
    )
    origin_attempt_ref: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    origin_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    origin_modality: Mapped[TrainingModality] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    content_encrypted: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "origin_attempt_ref", name="uq_training_saved_origin"),
        CheckConstraint("revision > 0", name="ck_training_saved_revision"),
        CheckConstraint("origin_modality IN ('written','live')", name="ck_training_saved_modality"),
        Index("ix_training_saved_history", "user_id", "origin_created_at", "id"),
    )


class TrainingCommandReceipt(BaseModel):
    """Content-free replay survives resource deletion but expires after its grant."""

    __tablename__ = "training_command_receipts"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    command_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    # A creation counts against its own feature's daily allowance only.
    feature: Mapped[str | None] = mapped_column(String(32))
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    result_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    __table_args__ = (
        UniqueConstraint("user_id", "command_id", name="uq_training_command_owner"),
        Index(
            "uq_training_creation_resource",
            "resource_id",
            unique=True,
            postgresql_where=text("operation = 'create'"),
        ),
        CheckConstraint("result_revision > 0", name="ck_training_receipt_revision"),
    )


class TrainingLineage(BaseModel):
    """Immutable reverse dependencies survive deletion of their ancestor metadata."""

    __tablename__ = "training_lineage"

    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    descendant_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    ancestor_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["descendant_id", "user_id"],
            ["training_attempts.id", "training_attempts.user_id"],
            ondelete="CASCADE",
            name="fk_training_lineage_owner",
        ),
        UniqueConstraint("descendant_id", "ancestor_id", name="uq_training_lineage"),
        CheckConstraint("descendant_id <> ancestor_id", name="ck_training_lineage_no_self"),
    )


class TrainingCheckpoint(BaseModel):
    """An immutable acknowledged boundary; its words remain in the transient payload."""

    __tablename__ = "training_checkpoints"

    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    attempt_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    watermark: Mapped[int] = mapped_column(BigInteger, nullable=False)
    evidence_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    prefix_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    resistance: Mapped[str] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["attempt_id", "user_id"],
            ["training_attempts.id", "training_attempts.user_id"],
            ondelete="CASCADE",
            name="fk_training_checkpoint_owner",
        ),
        CheckConstraint("watermark >= 0 AND revision > 0", name="ck_training_checkpoint_boundary"),
    )

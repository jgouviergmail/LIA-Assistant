"""Separate erasable coaching payloads from content-free execution ownership."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel, liveness_attested_column


class FocusExecution(BaseModel):
    """Capacity debt survives content/account erasure until its producer is joined."""

    __tablename__ = "focus_executions"

    user_id: Mapped[UUID] = mapped_column(index=True)
    interval_id: Mapped[UUID] = mapped_column(index=True)
    generation: Mapped[int] = mapped_column(BigInteger, nullable=False)
    run_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    owner_token: Mapped[UUID] = mapped_column(nullable=False)
    worker_boot_id: Mapped[UUID] = mapped_column(nullable=False)
    phase: Mapped[str] = mapped_column(String(16), default="reserved", nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    focus_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    coaching_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_revision: Mapped[int | None] = mapped_column(BigInteger)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    usage_state: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    decision_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    operator_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    liveness_attested: Mapped[bool] = liveness_attested_column()

    __table_args__ = (
        CheckConstraint(
            "phase IN ('reserved','running','closed')", name="ck_focus_execution_phase"
        ),
        CheckConstraint(
            "outcome IN ('pending','answered','revoked','cancelled','failed','not_sent','unknown')",
            name="ck_focus_execution_outcome",
        ),
        CheckConstraint(
            "usage_state IN ('pending','available','unavailable','not_sent')",
            name="ck_focus_execution_usage",
        ),
        Index(
            "uq_focus_unclosed_owner",
            "user_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
    )


class FocusAttempt(BaseModel):
    """Only private payload: deleting it cannot free or authorize execution."""

    __tablename__ = "focus_attempts"

    id: Mapped[UUID] = mapped_column(
        ForeignKey("focus_executions.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    interval_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("focus_intervals.id", ondelete="SET NULL")
    )
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    source_ticket_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="SET NULL")
    )
    source_digest: Mapped[str | None] = mapped_column(String(64))
    input_encrypted: Mapped[str | None] = mapped_column(Text)
    result_encrypted: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    __table_args__ = (
        CheckConstraint("purpose IN ('prepare','help','recap')", name="ck_focus_attempt_purpose"),
        CheckConstraint("source_kind IN ('none','ticket')", name="ck_focus_attempt_source"),
    )

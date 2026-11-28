"""Private interval payloads, independent kept copies and bounded command receipts."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class FocusInterval(BaseModel):
    """One owner's timing and encrypted work; never a conversation or a task run."""

    __tablename__ = "focus_intervals"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    generation: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(32))
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    resume_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ticket_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="SET NULL")
    )
    content_encrypted: Mapped[str | None] = mapped_column(Text)
    edits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        CheckConstraint("revision > 0 AND generation > 0", name="ck_focus_interval_revision"),
        CheckConstraint("duration_seconds > 0 AND resume_seconds >= 0", name="ck_focus_duration"),
        CheckConstraint(
            "phase IN ('prepared','active','paused','ended','stopped','discarded')",
            name="ck_focus_phase",
        ),
        CheckConstraint(
            "(phase = 'paused' AND paused_at IS NOT NULL AND deadline_at IS NOT NULL AND deadline_at > paused_at "
            "AND started_at IS NOT NULL AND ended_at IS NULL) OR "
            "(phase <> 'paused' AND paused_at IS NULL)",
            name="ck_focus_pause",
        ),
        # One open clock per account; paused sessions wait beside it.
        Index(
            "uq_focus_open_clock_owner",
            "user_id",
            unique=True,
            postgresql_where=text("phase IN ('prepared','active')"),
        ),
    )


class FocusOutcome(BaseModel):
    """Explicit personal copy; the original interval can disappear independently."""

    __tablename__ = "focus_outcomes"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    interval_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("focus_intervals.id", ondelete="SET NULL"), unique=True
    )
    ticket_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workboard_tickets.id", ondelete="SET NULL")
    )
    revision: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    content_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    coach_encrypted: Mapped[str | None] = mapped_column(Text)


class FocusCommandReceipt(BaseModel):
    """Content-free command replay, creation quota and single-use grant consumption."""

    __tablename__ = "focus_command_receipts"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    command_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    result_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    grant_nonce: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    __table_args__ = (Index("uq_focus_command_owner", "user_id", "command_id", unique=True),)

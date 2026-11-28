"""Content-free shared deadlines; membership never owns another person's work."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class FocusRhythm(BaseModel):
    """An expiring timing commitment with no private content or owner identity."""

    __tablename__ = "focus_rhythms"

    revision: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    state: Mapped[str] = mapped_column(String(16), default="lobby", nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    admission_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    edits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        CheckConstraint("state IN ('lobby','running','closed')", name="ck_focus_rhythm_state"),
    )


class FocusMembership(BaseModel):
    """A person's explicit sharing consent; only joined participants are projected."""

    __tablename__ = "focus_memberships"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    rhythm_id: Mapped[UUID] = mapped_column(
        ForeignKey("focus_rhythms.id", ondelete="CASCADE"), index=True
    )
    interval_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("focus_intervals.id", ondelete="SET NULL")
    )
    invited_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    organizer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    future_admissions: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    focus_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    peers_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        Index("uq_focus_member", "rhythm_id", "user_id", unique=True),
        Index(
            "uq_focus_joined_owner",
            "user_id",
            unique=True,
            postgresql_where=text("state = 'joined'"),
        ),
        CheckConstraint("state IN ('invited','joined','left')", name="ck_focus_member_state"),
    )

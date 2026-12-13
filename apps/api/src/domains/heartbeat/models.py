"""
SQLAlchemy model for the Heartbeat domain.

Models:
- HeartbeatNotification: Audit trail for sent heartbeat proactive notifications.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import UUIDMixin
from src.infrastructure.database.session import Base

#: What can wake a heartbeat decision: the periodic tick, a push notification
#: (ADR-261) or an anticipated moment (ADR-281). The audit row keeps it.
HeartbeatTrigger = Literal["tick", "push", "moment"]


class HeartbeatNotification(Base, UUIDMixin):
    """
    Audit trail for sent heartbeat proactive notifications.

    Tracks notifications sent to users with content, sources used,
    decision reasoning, and user feedback.

    NOTE: This is an audit table — no updated_at column.
    Notifications are immutable once created (except user_feedback).

    Attributes:
        user_id: Reference to user
        run_id: Unique ID linking to token tracking
        content: The notification message sent to the user
        content_hash: SHA256 hash for exact deduplication
        sources_used: JSON list of source types used (e.g. ["calendar", "weather"])
        decision_reason: LLM's reason for deciding to notify
        priority: Notification priority level (low, medium, high)
        user_feedback: User's feedback if provided (thumbs_up, thumbs_down)
        tokens_in: Input tokens consumed (decision + message phases)
        tokens_out: Output tokens consumed (decision + message phases)
        model_name: LLM model used for message generation
        created_at: Timestamp of notification creation
    """

    __tablename__ = "heartbeat_notifications"

    # Audit timestamp (no updated_at for immutable audit records)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # Foreign keys
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Token tracking linkage
    run_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
    )

    # Content
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    # Context metadata
    sources_used: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="JSON list of source types used (e.g. calendar, weather).",
    )
    decision_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="LLM's reason for deciding to notify.",
    )
    priority: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        server_default="low",
        comment="Notification priority: low, medium, high.",
    )

    # User feedback
    user_feedback: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="User feedback: thumbs_up or thumbs_down.",
    )

    # ADR-214 amendment (2026-09-03): WHEN the thumb was given — a presence
    # source for the rhythm detector (a sent notification never is).
    feedback_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the user gave feedback (presence source).",
    )

    # ADR-375 amendment (2026-12-08): WHEN the person's own next message
    # directly followed this notification in its discussion. Three notifications
    # in four end with a question and nobody gives a thumb: the answer typed in
    # the chat is the reaction that exists. Written once; whoever reads it
    # applies the freshness window (HEARTBEAT_REPLY_WINDOW_MINUTES).
    replied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the person's next own message directly followed this notification.",
    )

    # What woke the decision: the periodic tick, a push notification (ADR-261)
    # or an anticipated moment (ADR-281) — ``HeartbeatTrigger``.
    trigger: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="tick",
        comment="tick | push | moment — what triggered this decision.",
    )

    # ADR-214 — the learned habit a past missed-routine offer carried. The
    # offer is retired (ADR-375): nothing writes or reads this column any
    # more; it stays as the record of what earlier notifications offered (a
    # removal takes the capability, never the record — ADR-280). SET NULL
    # keeps the row honest when the habit is deleted.
    habit_offer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user_habits.id", ondelete="SET NULL"),
        nullable=True,
        comment="Habit surfaced as a missed-routine offer, if any.",
    )

    # Token tracking
    tokens_in: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    tokens_out: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    model_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    __table_args__ = (Index("ix_heartbeat_notifications_user_created", "user_id", "created_at"),)

    def __repr__(self) -> str:
        return (
            f"<HeartbeatNotification(id={self.id}, priority={self.priority}, "
            f"feedback={self.user_feedback})>"
        )

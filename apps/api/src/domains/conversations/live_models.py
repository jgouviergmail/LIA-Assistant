"""Content-free native Live authority and ordinary-only temporary relay prose."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import CONVERSATION_RUN_ID_MAX_LENGTH
from src.core.conversation_execution import ExecutionPhase
from src.infrastructure.database.models import BaseModel


class LiveReservation(BaseModel):
    """Operational ownership survives erasure; a missing destination never proves a join."""

    __tablename__ = "live_reservations"

    user_id: Mapped[UUID] = mapped_column(nullable=False)
    ordinary_execution_id: Mapped[UUID | None] = mapped_column(nullable=True, unique=True)
    feature: Mapped[str | None] = mapped_column(String(32), nullable=True)
    attempt_id: Mapped[UUID | None] = mapped_column(nullable=True)
    attempt_revision: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    generation: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    capability_revision: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_revision: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    live_capability_revision: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    phase: Mapped[ExecutionPhase] = mapped_column(
        SAEnum(
            ExecutionPhase,
            name="live_reservation_phase",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda values: [v.value for v in values],
            validate_strings=True,
        ),
        default=ExecutionPhase.RUNNING,
    )
    fence: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False)
    owner_token: Mapped[UUID] = mapped_column(default=uuid4, nullable=False)
    worker_id: Mapped[UUID] = mapped_column(nullable=False)
    run_id: Mapped[str] = mapped_column(String(CONVERSATION_RUN_ID_MAX_LENGTH), nullable=False)
    stream_id: Mapped[str] = mapped_column(String(CONVERSATION_RUN_ID_MAX_LENGTH), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    capacity_held: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    capacity_release_pending: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_live_owner"),
        Index(
            "uq_live_reservation_active_owner",
            "user_id",
            unique=True,
            postgresql_where=phase != ExecutionPhase.CLOSED,
        ),
        Index("uq_live_reservation_owner_stream", "user_id", "stream_id", unique=True),
        CheckConstraint(
            "(ordinary_execution_id IS NOT NULL AND feature IS NULL AND attempt_id IS NULL "
            "AND attempt_revision IS NULL AND generation IS NULL AND capability_revision IS NULL AND source_revision IS NULL AND live_capability_revision IS NULL) OR "
            "(ordinary_execution_id IS NULL AND feature IS NOT NULL AND attempt_id IS NOT NULL "
            "AND attempt_revision IS NOT NULL AND attempt_revision >= 0 "
            "AND generation IS NOT NULL AND generation > 0 AND capability_revision IS NOT NULL AND live_capability_revision IS NOT NULL)",
            name="ck_live_destination",
        ),
        CheckConstraint("fence > 0", name="ck_live_fence"),
        CheckConstraint("(phase = 'closed') = (closed_at IS NOT NULL)", name="ck_live_closed_at"),
        CheckConstraint(
            "(NOT capacity_release_pending OR capacity_held) AND (phase <> 'closed' OR NOT capacity_held)",
            name="ck_live_capacity",
        ),
    )


class ConversationReservationRecap(BaseModel):
    """Ordinary relay prose remains attached to its protected discussion execution."""

    __tablename__ = "conversation_reservation_recaps"

    work_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_reservation_work.id", ondelete="CASCADE"),
        unique=True,
    )
    execution_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_executions.id", ondelete="CASCADE"),
        index=True,
    )
    content_encrypted: Mapped[str] = mapped_column(Text, nullable=False)

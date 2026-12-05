"""Content-free unfinished work survives account, payload and source erasure."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Index, String, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.domains.training.errors import TrainingFailure
from src.infrastructure.database.models import BaseModel, liveness_attested_column

ExecutionOutcome = Literal["answered", "revoked", "cancelled", "failed", "not_sent", "unknown"]
UsageState = Literal["pending", "available", "unavailable", "not_sent"]


class TrainingExecution(BaseModel):
    """Only joined completion or an attested stopped boot frees the producer's slot."""

    __tablename__ = "training_executions"

    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    attempt_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    owner_token: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    worker_boot_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    capability_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    feature: Mapped[str] = mapped_column(String(32), nullable=False)
    source_revision: Mapped[int | None] = mapped_column(BigInteger)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    outcome: Mapped[ExecutionOutcome | None] = mapped_column(String(16))
    failure_code: Mapped[TrainingFailure | None] = mapped_column(String(48))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    usage_state: Mapped[UsageState] = mapped_column(String(16), nullable=False, default="pending")
    decision_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    operator_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    liveness_attested: Mapped[bool] = liveness_attested_column()

    __table_args__ = (
        CheckConstraint("revision > 0", name="ck_training_execution_revision"),
        CheckConstraint(
            "purpose IN ('actor','prepare','help','feedback','research_before','research_during')",
            name="ck_training_execution_purpose",
        ),
        CheckConstraint(
            "phase IN ('reserved','running','closed')", name="ck_training_execution_phase"
        ),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('answered','revoked','cancelled','failed','not_sent','unknown')",
            name="ck_training_execution_outcome",
        ),
        CheckConstraint(
            "usage_state IN ('pending','available','unavailable','not_sent')",
            name="ck_training_execution_usage",
        ),
        CheckConstraint(
            "(phase = 'closed') = (closed_at IS NOT NULL)",
            name="ck_training_execution_closed",
        ),
        Index(
            "uq_training_open_producer",
            "user_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
    )

"""Content-free durable ownership of account directory writers, never a timed lease."""

from uuid import UUID

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel, liveness_attested_column


class AccountFileWriter(BaseModel):
    """An unknown writer blocks erasure until its exact boot is proven stopped.

    No FK or TTL may erase this evidence. Joined completion removes the exact
    unique row; an operator, or the server's attestation that an attested writer's
    boot is gone (ADR-378 amendment 2026-12-04), releases a writer that never joins.
    There is no path, filename, credential or user content here.
    """

    __tablename__ = "account_file_writers"

    user_id: Mapped[UUID] = mapped_column(nullable=False)
    worker_id: Mapped[UUID] = mapped_column(nullable=False)
    liveness_attested: Mapped[bool] = liveness_attested_column()

    __table_args__ = (
        Index("ix_account_file_writers_owner", "user_id"),
        Index("ix_account_file_writers_boot", "worker_id"),
    )

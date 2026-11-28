"""Native usage ingestion receipts; recovery never repeats a provider request."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class UsagePersistenceBatch(BaseModel):
    """A durable facts-only usage envelope and its atomic ledger acknowledgment.

    Deliberately no cascading account FK: usage already incurred survives account
    erasure just as native token logs do. The envelope holds billing facts only,
    not prompts, answers, image prompt previews or source text.
    """

    __tablename__ = "usage_persistence_batches"

    user_id: Mapped[UUID] = mapped_column(index=True)
    run_id: Mapped[str] = mapped_column(String(255), nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    envelope: Mapped[str] = mapped_column(Text, nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_usage_batch_pending", "applied_at", "created_at"),)

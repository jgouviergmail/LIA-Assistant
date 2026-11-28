"""Content-free personal Live observations retained with each repetition's history."""

from decimal import Decimal
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Index, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import TRAINING_LIVE_COST_PRECISION, TRAINING_LIVE_COST_SCALE
from src.infrastructure.database.models import BaseModel


class TrainingLiveUsage(BaseModel):
    """One connection, one cumulative observation; no platform accounting relationship."""

    __tablename__ = "training_live_usage"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # A retained selection can outlive the transient attempt's words.
    attempt_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    generation: Mapped[int] = mapped_column(BigInteger, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(256), nullable=False)
    usd_eur_rate: Mapped[Decimal] = mapped_column(
        Numeric(TRAINING_LIVE_COST_PRECISION, TRAINING_LIVE_COST_SCALE), nullable=False
    )
    rates: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB(none_as_null=True))
    observation: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB(none_as_null=True))
    vendor_bill: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB(none_as_null=True))
    provider_conversation_id: Mapped[str | None] = mapped_column(String(128))
    tokens: Mapped[int | None] = mapped_column(BigInteger)
    cost_eur: Mapped[Decimal | None] = mapped_column(
        Numeric(TRAINING_LIVE_COST_PRECISION, TRAINING_LIVE_COST_SCALE)
    )
    seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    finalized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (
        Index(
            "uq_training_live_vendor_conversation",
            "user_id",
            "provider",
            "provider_conversation_id",
            unique=True,
        ),
    )

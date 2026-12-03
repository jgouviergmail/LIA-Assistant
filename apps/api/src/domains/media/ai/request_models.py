"""Content-free, non-expiring authority for one paid Media gesture."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class MediaAIRequest(BaseModel):
    """An admitted owner never transfers; cache loss can lose an answer, never authorize one."""

    __tablename__ = "media_ai_requests"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[UUID] = mapped_column(nullable=False)
    owner_token: Mapped[UUID] = mapped_column(unique=True, nullable=False)
    run_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    feature: Mapped[str] = mapped_column(String(16), nullable=False)
    request_digest: Mapped[str] = mapped_column(Text, nullable=False)
    config_digest: Mapped[str] = mapped_column(Text, nullable=False)
    facts_digest: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="admitted")
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cost_known: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    usage: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    response_origin: Mapped[str | None] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        UniqueConstraint("user_id", "request_id", name="uq_media_ai_request_gesture"),
        CheckConstraint(
            "state IN ('admitted','succeeded','failed','unknown')", name="ck_media_ai_request_state"
        ),
        CheckConstraint(
            "feature IN ('tonight','search','why','translate')", name="ck_media_ai_request_feature"
        ),
        CheckConstraint(
            "response_origin IN ('generated','held','no_model')", name="ck_media_ai_request_origin"
        ),
    )

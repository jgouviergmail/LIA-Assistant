"""Opaque mail composition identities and separately erasable imported words."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel

HandoffSource = Literal["attempt", "saved"]
HandoffState = Literal["ready", "running", "saved", "unknown"]


class TrainingMailHandoff(BaseModel):
    """Content-free native submission identity survives deletion or expiry of its words."""

    __tablename__ = "training_mail_handoffs"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source_kind: Mapped[HandoffSource] = mapped_column(String(16), nullable=False)
    source_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    source_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    text_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[HandoffState] = mapped_column(String(16), nullable=False, default="ready")
    claim_token: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    draft_id: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("source_kind IN ('attempt','saved')", name="ck_training_mail_source"),
        CheckConstraint("source_revision > 0", name="ck_training_mail_revision"),
        CheckConstraint("expires_at > created_at", name="ck_training_mail_lifetime"),
        CheckConstraint(
            "state IN ('ready','running','saved','unknown')", name="ck_training_mail_state"
        ),
        CheckConstraint(
            "state = 'ready' OR claim_token IS NOT NULL", name="ck_training_mail_claim"
        ),
        CheckConstraint("state <> 'saved' OR draft_id IS NOT NULL", name="ck_training_mail_saved"),
        Index("ix_training_mail_source", "source_kind", "source_id"),
        Index("ix_training_mail_expiry", "expires_at", "id"),
    )


class TrainingMailPayload(BaseModel):
    """A selected editable preview, never included in a native server backup."""

    __tablename__ = "training_mail_payloads"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("training_mail_handoffs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    body_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    html_encrypted: Mapped[str | None] = mapped_column(Text)

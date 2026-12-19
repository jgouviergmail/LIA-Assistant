"""The keys of external access: one grant per device, its secrets as SHA-256 digests only.

A grant is what the person authorized: a device with its label and, for an API key, its level and
its answer option; an Audio Direct key carries neither (the table's checks hold it).
Its tokens are the secrets that open it — one at a time for a personal key; a rotation revokes the
previous one at once. A token can only point at a grant of its own account: the composite foreign
key ``(user_id, grant_id)`` makes a cross-account row impossible, whatever a caller passes.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class ExternalAccessGrant(BaseModel):
    """One device or program the person let talk to LIA."""

    __tablename__ = "external_access_grants"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account that made the key; the key leaves with the account.",
    )
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="personal_key | audio_direct_key."
    )
    label_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, comment="The person's own words for the device, encrypted."
    )
    access_level: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        comment="read | standard | full for an API key; none for an Audio Direct key.",
    )
    concise_answers: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
        comment="Answers as short as their facts allow.",
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="When the key stopped; NULL while it holds."
    )
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_external_access_grants_owner_id"),
        Index("ix_external_access_grants_owner", "user_id", "revoked_at"),
        CheckConstraint(
            "kind IN ('personal_key','audio_direct_key')", name="ck_external_access_grants_kind"
        ),
        # ``IS NOT NULL`` is spelled out: a check fails only on FALSE, and ``NULL IN (…)`` is
        # NULL, which would let an API key through without a level.
        CheckConstraint(
            "(kind = 'personal_key' AND access_level IS NOT NULL "
            "AND access_level IN ('read','standard','full')) OR "
            "(kind = 'audio_direct_key' AND access_level IS NULL AND NOT concise_answers)",
            name="ck_external_access_grants_level",
        ),
    )


class ExternalAccessToken(BaseModel):
    """One secret of a grant, kept as its SHA-256 hex digest; the secret itself is never stored."""

    __tablename__ = "external_access_tokens"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    grant_id: Mapped[UUID] = mapped_column(nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, comment="personal.")
    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        comment="SHA-256 hex of the secret; the secret is never stored.",
    )
    token_prefix: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="The secret's first characters, shown in the list."
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "grant_id"],
            ["external_access_grants.user_id", "external_access_grants.id"],
            ondelete="CASCADE",
            name="fk_external_access_tokens_grant",
        ),
        Index("ix_external_access_tokens_grant", "grant_id"),
        CheckConstraint("kind IN ('personal')", name="ck_external_access_tokens_kind"),
    )

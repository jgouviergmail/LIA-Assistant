"""What answers a card in the person's place (ADR-418).

A GRANT: the person stops LIA asking before one act toward one target. One row per grant.
Revoking stamps ``revoked_at`` and keeps the row; at most one ACTIVE grant per (account,
act, target), held by a partial unique index. A draft is judged against the grants that
were active when it was BUILT (``authority/standing``): a grant typed while a card waits
never answers that card.

A WAIVER: the words of the person's own message that dispensed ONE draft from its card
(C4, ``authority/message_waiver``), kept so the register shows them beside the act. The
words rest encrypted.

Both are the person's: exported with their account and purged when it is deleted (the
account row is soft-deleted, so the purge deletes them; the CASCADE serves a hard
delete); a reset of the conversations keeps them.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import (
    ACT_AUTHORIZATION_ACT_MAX_LENGTH,
    ACT_AUTHORIZATION_TARGET_MAX_LENGTH,
    ACT_MESSAGE_WAIVER_DRAFT_ID_MAX_LENGTH,
)
from src.infrastructure.database.models import BaseModel


class ActAuthorization(BaseModel):
    """The person's « stop asking » for one act toward one target."""

    __tablename__ = "act_authorizations"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account that granted it; the grant leaves with the account.",
    )
    act: Mapped[str] = mapped_column(
        String(ACT_AUTHORIZATION_ACT_MAX_LENGTH),
        nullable=False,
        comment="The act, as authority/acts.Act names it.",
    )
    target_kind: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="address | phone | own | site (authority/acts.TargetKind).",
    )
    target: Mapped[str] = mapped_column(
        String(ACT_AUTHORIZATION_TARGET_MAX_LENGTH),
        nullable=False,
        comment="The normalised target a draft's reader yields (authority/acts).",
    )
    granted_from: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="card: from a confirmation card; settings: typed in the settings.",
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the person withdrew it; NULL while it holds.",
    )

    __table_args__ = (
        Index(
            "uq_act_authorizations_active",
            "user_id",
            "act",
            "target_kind",
            "target",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("ix_act_authorizations_user_id", "user_id"),
        # Every authority/acts.TargetKind, held equal by test_models.py; a new kind is a migration.
        CheckConstraint(
            "target_kind IN ('address', 'phone', 'own', 'site')",
            name="ck_act_authorizations_target_kind",
        ),
        CheckConstraint(
            "granted_from IN ('card', 'settings')",
            name="ck_act_authorizations_granted_from",
        ),
    )


class ActMessageWaiver(BaseModel):
    """The words of the person's own message that dispensed one draft from its card."""

    __tablename__ = "act_message_waivers"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account whose message it was; purged with it.",
    )
    draft_id: Mapped[str] = mapped_column(
        String(ACT_MESSAGE_WAIVER_DRAFT_ID_MAX_LENGTH),
        nullable=False,
        comment="The draft the words answered: the register's approval_ref for its act.",
    )
    act: Mapped[str] = mapped_column(
        String(ACT_AUTHORIZATION_ACT_MAX_LENGTH),
        nullable=False,
        comment="The act, as authority/acts.Act names it.",
    )
    passage_encrypted: Mapped[str] = mapped_column(
        Text(),
        nullable=False,
        comment="The person's words that waived the card, Fernet-encrypted.",
    )

    __table_args__ = (Index("uq_act_message_waivers_draft", "user_id", "draft_id", unique=True),)

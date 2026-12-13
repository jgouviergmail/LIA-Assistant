"""
Notifications domain models (database entities).

Manages FCM (Firebase Cloud Messaging) tokens for push notifications
and admin broadcast messages.
"""

import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.infrastructure.database.models import BaseModel

if TYPE_CHECKING:
    from src.domains.users.models import User


class UserFCMToken(BaseModel):
    """
    FCM token for push notifications.

    Each user can have multiple tokens (one per device).
    Tokens are used by Firebase Cloud Messaging to send push notifications.
    """

    __tablename__ = "user_fcm_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Owner of the FCM token",
    )

    # FCM Token (can be very long)
    token: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
        comment="Firebase Cloud Messaging token",
    )

    # Device information
    device_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Device type: 'android', 'ios', 'web'",
    )
    device_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Human-readable device name (e.g., 'iPhone de Jean')",
    )

    # Token status
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        comment="Whether the token is active (False if FCM reports invalid)",
    )

    # Usage tracking
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Last time a notification was sent to this token",
    )

    # Error tracking for invalid tokens
    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Last FCM error for this token (for debugging)",
    )

    # Relationship
    user: Mapped[User] = relationship(back_populates="fcm_tokens")

    def __repr__(self) -> str:
        return (
            f"<UserFCMToken(id={self.id}, user_id={self.user_id}, device_type={self.device_type})>"
        )


class NtfySubscription(BaseModel):
    """A topic on an ntfy server the person's apps subscribe to (ADR-391).

    The topic is a password — whoever knows it reads what is published to it — and the access
    token a credential: both are stored encrypted (``encrypt_data``). An INSTANCE subscription
    names no server: LIA publishes to the one the operator declares now, so a server that moves
    takes its subscriptions along. A refusal is remembered, never a reason to delete: doubt
    never deletes a way to reach someone.
    """

    __tablename__ = "ntfy_subscriptions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="The account the notifications are for.",
    )
    server_kind: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment="instance (the operator's server) | custom (a public server the person chose).",
    )
    server_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="The custom server's https address; NULL for the instance server.",
    )
    topic_encrypted: Mapped[str] = mapped_column(
        Text, nullable=False, comment="The topic, encrypted: it is a password."
    )
    token_encrypted: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="The person's access token on a custom server, encrypted."
    )
    content: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="minimal",
        server_default="minimal",
        comment="minimal (a notice that LIA has something) | full (the words themselves).",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    last_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="Last publication the server accepted."
    )
    last_error_code: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="Outcome of the last refused publication (NtfyOutcome)."
    )
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("server_kind IN ('instance', 'custom')", name="ck_ntfy_server_kind"),
        CheckConstraint(
            "(server_kind = 'instance') = (server_url IS NULL)", name="ck_ntfy_server_url"
        ),
        CheckConstraint(
            "server_kind = 'custom' OR token_encrypted IS NULL", name="ck_ntfy_instance_token"
        ),
        CheckConstraint("content IN ('minimal', 'full')", name="ck_ntfy_content"),
    )

    def __repr__(self) -> str:
        return f"<NtfySubscription(id={self.id}, user_id={self.user_id}, kind={self.server_kind})>"


class BroadcastAudience(str, Enum):
    """Who a broadcast is addressed to (ADR-312).

    A ``str`` enum stored as its lowercase value in a ``String(20)`` column (the
    peers pattern), so a raw string read back compares equal to a member.
    """

    #: Every active account at send time.
    ALL = "all"
    #: The accounts listed in ``admin_broadcast_recipients``, and nobody else.
    SELECTED = "selected"


class AdminBroadcast(BaseModel):
    """
    Broadcast message sent by an admin to all active users or to a selection.

    Used for important announcements. Tracks delivery stats (FCM sent/failed),
    links to read receipts, and — since ADR-312 — says who it was addressed to:
    a targeted broadcast used to be stored without its recipients, and the
    unread listing then served it to every account at its next sign-in.
    """

    __tablename__ = "admin_broadcasts"

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="The broadcast message content",
    )

    source_language: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment=(
            "Language every translation is made from, at send time and on a late "
            "read: the sending admin's account language (ADR-323)"
        ),
    )

    audience: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=BroadcastAudience.ALL.value,
        server_default=BroadcastAudience.ALL.value,
        comment=(
            "Who the broadcast is addressed to: all (every active account at send "
            "time) | selected (the admin_broadcast_recipients rows) — ADR-312."
        ),
    )

    sent_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Admin user who sent the broadcast (NULL if admin account was hard-deleted)",
    )

    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the broadcast expires (null = never)",
    )

    message_translations: Mapped[dict[str, str] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Cached translations {language: text}. Filled at send time, "
            "lazily backfilled on read for historical broadcasts — reading "
            "an already-translated broadcast costs 0 LLM calls (N-213.2)"
        ),
    )

    # Delivery stats
    total_recipients: Mapped[int] = mapped_column(
        default=0,
        comment="Total number of active users at send time",
    )
    fcm_sent: Mapped[int] = mapped_column(
        default=0,
        comment="Number of FCM notifications successfully sent",
    )
    fcm_failed: Mapped[int] = mapped_column(
        default=0,
        comment="Number of FCM notifications that failed",
    )

    # Relationships
    sender: Mapped[User] = relationship("User", foreign_keys=[sent_by])
    reads: Mapped[list[UserBroadcastRead]] = relationship(
        back_populates="broadcast",
        cascade="all, delete-orphan",
    )

    # Recent-broadcasts listing (ordered by created_at).
    __table_args__ = (Index("ix_admin_broadcasts_created_at", "created_at"),)

    def __repr__(self) -> str:
        return (
            f"<AdminBroadcast(id={self.id}, sent_by={self.sent_by}, created_at={self.created_at})>"
        )


class UserBroadcastRead(BaseModel):
    """
    Tracks which users have read which broadcasts.

    Used to ensure every user sees every broadcast message,
    even if they were offline when it was sent.
    """

    __tablename__ = "user_broadcast_reads"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="User who read the broadcast",
    )

    broadcast_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("admin_broadcasts.id", ondelete="CASCADE"),
        nullable=False,
        comment="Broadcast that was read",
    )

    __table_args__ = (
        UniqueConstraint("user_id", "broadcast_id", name="uq_user_broadcast_read"),
        Index("ix_user_broadcast_reads_user_id", "user_id"),
    )

    # Relationships
    user: Mapped[User] = relationship("User")
    broadcast: Mapped[AdminBroadcast] = relationship(back_populates="reads")

    def __repr__(self) -> str:
        return f"<UserBroadcastRead(user_id={self.user_id}, broadcast_id={self.broadcast_id})>"


class AdminBroadcastRecipient(BaseModel):
    """One account a SELECTED broadcast is addressed to (ADR-312).

    Written in the transaction that creates the broadcast, from the accounts the
    send actually resolved (active ones). Read by the unread listing — a
    broadcast addressed to others is neither served nor counted in a reader's
    window — and by the admin history, which names a sample of them.
    """

    __tablename__ = "admin_broadcast_recipients"

    broadcast_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("admin_broadcasts.id", ondelete="CASCADE"),
        nullable=False,
        comment="The selected-audience broadcast",
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="An account the broadcast is addressed to",
    )

    __table_args__ = (
        UniqueConstraint("broadcast_id", "user_id", name="uq_admin_broadcast_recipients"),
        # The unread listing probes « is this reader a recipient » per broadcast.
        Index("ix_admin_broadcast_recipients_user_id", "user_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<AdminBroadcastRecipient(broadcast_id={self.broadcast_id}, user_id={self.user_id})>"
        )


class NotificationPreference(BaseModel):
    """The channels one account switched, per event (ADR-406).

    ONE row per account holding only what the person CHANGED, ``{event: {channel:
    bool}}``: an event or a channel nobody switched reads as on. Written one switch at
    a time by an atomic upsert, so two devices flipping two switches at once both win.
    """

    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account whose choices these are.",
    )
    overrides: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="{event: {push|toast|banner: bool}} — only what the person switched.",
    )

    # The upsert's conflict target: one row per account.
    __table_args__ = (UniqueConstraint("user_id", name="uq_notification_preferences_user"),)

    def __repr__(self) -> str:
        return f"<NotificationPreference(user_id={self.user_id})>"


class NotificationNotice(BaseModel):
    """One unread notification in the banner: a POINTER, never a copy (ADR-406).

    It points at the record the person will read — the chat message LIA archived, or
    the SMS received — and dies with it: both keys cascade a DELETE (a reset, an erased
    SMS, a purge), and neither is ever rewritten, so no FK action can leave a row the
    one-target CHECK refuses (ADR-276). Reading or dismissing it deletes it; the record
    itself stays where it is. One notice per record: a replayed delivery adds nothing.
    """

    __tablename__ = "notification_notices"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="The account the notice waits for.",
    )
    event: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="The NotificationEvent it belongs to (its icon and label).",
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversation_messages.id", ondelete="CASCADE"),
        nullable=True,
        comment="The chat message it points at, when LIA archived one.",
    )
    sms_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="The received SMS it points at.",
    )

    __table_args__ = (
        # The SMS is the SAME account's: the pair names its row (sms_messages (user_id, id)).
        ForeignKeyConstraint(
            ["user_id", "sms_message_id"],
            ["sms_messages.user_id", "sms_messages.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "num_nonnulls(message_id, sms_message_id) = 1",
            name="ck_notification_notices_one_target",
        ),
        Index(
            "uq_notification_notices_message",
            "message_id",
            unique=True,
            postgresql_where=text("message_id IS NOT NULL"),
        ),
        Index(
            "uq_notification_notices_sms_message",
            "sms_message_id",
            unique=True,
            postgresql_where=text("sms_message_id IS NOT NULL"),
        ),
        # The banner's page: newest first, ending on the primary key (ADR-185).
        Index("ix_notification_notices_owner_recent", "user_id", "created_at", "id"),
    )

    def __repr__(self) -> str:
        return f"<NotificationNotice(id={self.id}, user_id={self.user_id}, event={self.event})>"

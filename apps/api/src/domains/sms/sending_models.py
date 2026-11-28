"""What an SMS sent from LIA owes the person: its hand-off, and the account's sending switch.

A sent SMS is an ``out`` row of ``sms_messages`` (the conversation); ``SmsOutgoing`` is its
hand-off to the iPhone, through a command e-mail from the person's own mailbox: claimed
(``queued``), attempted (``sending``), settled from an explicit outcome (``emailed``,
``failed``, ``unknown``). Nothing here ever says the SMS left the phone: LIA cannot know it.
``SmsSendingSettings`` is the person's explicit activation, the code the iPhone checks and
where the command e-mails go.
"""

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel

#: The states of a hand-off still under way: no erasure takes such a message (spec § 5.7).
IN_FLIGHT_STATES: Final = ("queued", "sending")


class SmsOutgoing(BaseModel):
    """The hand-off of one sent SMS to the iPhone, one recipient each."""

    __tablename__ = "sms_outgoing"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[UUID] = mapped_column(nullable=False, unique=True)
    submission_id: Mapped[UUID] = mapped_column(nullable=False)
    idempotency_key: Mapped[UUID] = mapped_column(nullable=False)
    author: Mapped[str] = mapped_column(String(16), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    attempt_token: Mapped[UUID | None] = mapped_column(nullable=True)
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    # The answered message; owned by the same account (checked by the sending door).
    in_reply_to_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("sms_messages.id", ondelete="SET NULL"), nullable=True
    )
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "message_id"],
            ["sms_messages.user_id", "sms_messages.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "idempotency_key", name="uq_sms_outgoing_idempotency"),
        CheckConstraint("author IN ('person', 'assistant')", name="ck_sms_outgoing_author"),
        CheckConstraint(
            "state IN ('queued', 'sending', 'emailed', 'failed', 'unknown')",
            name="ck_sms_outgoing_state",
        ),
        Index("ix_sms_outgoing_owner_created", "user_id", "created_at"),
    )


class SmsSendingSettings(BaseModel):
    """The account's explicit activation of SMS sending, its code, and where commands go."""

    __tablename__ = "sms_sending_settings"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    code_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    code_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Owner-keyed HMAC of where commands come from and go, as the person last confirmed it:
    # the Shortcut checks the sender, and its automation listens on the destination.
    destination_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # The address the person proved theirs for the commands; NULL: the mailbox's own.
    destination_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # A change in flight: the address to prove, the owner-keyed HMAC of the code e-mailed to it,
    # when that code left, the wrong codes typed since. The first three are set together.
    pending_destination_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_code_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pending_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pending_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    __table_args__ = (
        CheckConstraint(
            "(pending_destination_encrypted IS NULL) = (pending_code_digest IS NULL) "
            "AND (pending_code_digest IS NULL) = (pending_sent_at IS NULL)",
            name="ck_sms_sending_settings_pending_whole",
        ),
        CheckConstraint("pending_attempts >= 0", name="ck_sms_sending_settings_pending_attempts"),
    )

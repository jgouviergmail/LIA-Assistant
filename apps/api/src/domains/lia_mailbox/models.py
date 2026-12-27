"""The ledger of LIA's own mailbox: what arrived, and what LIA sent (spec 2026-12-23).

Two tables, both leaving with the account, and neither holding a word of an e-mail — no
address, no subject, no body: identifiers, instants and outcomes.

- ``lia_mailbox_messages``: one row per e-mail that arrived in the mailbox since it was
  connected. An e-mail the person wrote waits (``pending``), is claimed by ONE worker
  (``running``) with an owner token and the worker's boot, and is settled by that claim
  alone: ``answered``, ``asked`` (LIA's question left, the thread waits for its answer),
  ``refused`` (never run, and said) or ``failed`` (run, or left with an unknown outcome:
  never run again). Anything else that arrived is ``discarded`` as it is recorded, with
  the reason, then moved to the mailbox's trash.
- ``lia_mailbox_sent``: one row per e-mail LIA sent, CLAIMED before it leaves and closed
  from the provider's explicit result (ADR-263): ``sent``, ``failed``, or ``unknown`` when
  the answer was lost — never sent again. The identifier it left under is what a reply
  names; a question says when it was answered.

Enums are stored by VALUE, the vocabulary the code speaks. No constraint spans a column a
foreign-key action touches (ADR-276): ``answers_sent_id`` is unbound by ``SET NULL`` and
appears in none.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum, StrEnum
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel

#: A provider's identifier of a message or a thread.
_PROVIDER_ID_LENGTH = 64
#: A bounded code saying why: never a message, never a word of an e-mail.
REASON_MAX_LENGTH = 64
#: A graph run's identifier, as the token summaries name it.
_RUN_ID_LENGTH = 255


class ReceivedStatus(StrEnum):
    """Where an e-mail that arrived stands."""

    PENDING = "pending"
    RUNNING = "running"
    ANSWERED = "answered"
    ASKED = "asked"
    REFUSED = "refused"
    FAILED = "failed"
    DISCARDED = "discarded"


class SentKind(StrEnum):
    """Why LIA wrote."""

    #: The answer to an e-mail of the person's.
    ANSWER = "answer"
    #: A confirmation asked by e-mail: its answer comes back in its thread.
    QUESTION = "question"
    #: A notification the person chose to receive by e-mail.
    NOTIFICATION = "notification"
    #: An e-mail a tool sent during a turn (« send it to me »).
    TOOL = "tool"
    #: LIA saying it could not answer (a ceiling, a failure).
    NOTICE = "notice"


class SentStatus(StrEnum):
    """What became of an e-mail LIA set out to send."""

    CLAIMED = "claimed"
    SENT = "sent"
    FAILED = "failed"
    UNKNOWN = "unknown"


def _by_value(enum: type[Enum], name: str) -> SAEnum:
    return SAEnum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class LiaMailboxSent(BaseModel):
    """One e-mail LIA sent from its mailbox, claimed before it left."""

    __tablename__ = "lia_mailbox_sent"
    __table_args__ = (
        CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="ck_lia_mailbox_sent_at"),
        CheckConstraint(
            "question_settled_at IS NULL OR kind = 'question'",
            name="ck_lia_mailbox_sent_question",
        ),
        # What a reply names, and what was sent since an instant (the ceiling).
        Index("ix_lia_mailbox_sent_named", "user_id", "rfc_message_id"),
        Index("ix_lia_mailbox_sent_recent", "user_id", "created_at"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[SentKind] = mapped_column(
        _by_value(SentKind, "lia_mailbox_sent_kind"), nullable=False
    )
    status: Mapped[SentStatus] = mapped_column(
        _by_value(SentStatus, "lia_mailbox_sent_status"), nullable=False
    )
    #: Why it failed or is unknown: a code.
    reason: Mapped[str | None] = mapped_column(String(REASON_MAX_LENGTH), nullable=True)
    #: The ``Message-ID`` it left under: a reply names it (``In-Reply-To``, ``References``).
    rfc_message_id: Mapped[str] = mapped_column(Text, nullable=False)
    gmail_message_id: Mapped[str | None] = mapped_column(String(_PROVIDER_ID_LENGTH), nullable=True)
    gmail_thread_id: Mapped[str | None] = mapped_column(String(_PROVIDER_ID_LENGTH), nullable=True)
    #: The turn it belongs to, when it has one: its cost is read by this.
    run_id: Mapped[str | None] = mapped_column(String(_RUN_ID_LENGTH), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: When a question was answered, or given up: it is answered once.
    question_settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class LiaMailboxMessage(BaseModel):
    """One e-mail that arrived in LIA's mailbox, and what became of it."""

    __tablename__ = "lia_mailbox_messages"
    __table_args__ = (
        UniqueConstraint("user_id", "gmail_message_id", name="uq_lia_mailbox_messages_message"),
        # A running row carries a whole claim; any other row carries none of it.
        CheckConstraint(
            "(status = 'running') = (claim_token IS NOT NULL)",
            name="ck_lia_mailbox_messages_running",
        ),
        CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)"
            " AND (claim_token IS NULL) = (worker_boot_id IS NULL)"
            " AND (claim_token IS NOT NULL OR NOT liveness_attested)",
            name="ck_lia_mailbox_messages_claim",
        ),
        CheckConstraint(
            "(status IN ('pending', 'running')) = (settled_at IS NULL)",
            name="ck_lia_mailbox_messages_settled",
        ),
        CheckConstraint(
            "trashed_at IS NULL OR status = 'discarded'", name="ck_lia_mailbox_messages_trashed"
        ),
        # The sweep's reads: the person's e-mails waiting, the turns held by a boot, and
        # what was set aside and is not in the trash yet.
        Index(
            "ix_lia_mailbox_messages_pending",
            "user_id",
            "received_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "ix_lia_mailbox_messages_running",
            "worker_boot_id",
            postgresql_where=text("status = 'running'"),
        ),
        Index(
            "ix_lia_mailbox_messages_untrashed",
            "user_id",
            postgresql_where=text("status = 'discarded' AND trashed_at IS NULL"),
        ),
        Index("ix_lia_mailbox_messages_answers_sent_id", "answers_sent_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    gmail_message_id: Mapped[str] = mapped_column(String(_PROVIDER_ID_LENGTH), nullable=False)
    gmail_thread_id: Mapped[str] = mapped_column(String(_PROVIDER_ID_LENGTH), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[ReceivedStatus] = mapped_column(
        _by_value(ReceivedStatus, "lia_mailbox_message_status"), nullable=False
    )
    #: Why it was set aside, refused or failed: a code.
    reason: Mapped[str | None] = mapped_column(String(REASON_MAX_LENGTH), nullable=True)
    #: The turn that answered it: its cost is read by this.
    run_id: Mapped[str | None] = mapped_column(String(_RUN_ID_LENGTH), nullable=True)
    claim_token: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: The worker boot running its turn, and whether the server attested that boot alive
    #: when it claimed: only an attested claim is ever freed on the server's word (ADR-378).
    worker_boot_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    liveness_attested: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: When it was moved to the mailbox's trash (what was set aside, and nothing else).
    trashed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: The e-mail of LIA's it answers, when it is a reply to one.
    answers_sent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lia_mailbox_sent.id", ondelete="SET NULL"), nullable=True
    )

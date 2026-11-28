"""Inbox analysis persistence: the person's switch, one row per mail of the inbox, their rules.

- ``mail_analysis_preferences``: one row per person (created at the first change): the switch,
  the first day the analysis covers — required once it is on —, whether the person asked for
  the whole inbox instead (its newest mails, up to the bound: an explicit choice, never what
  a missing date means), whether a document's text is read with its mail, and the state of the
  mailbox read that feeds the rows — asked, done, mails left for the next read, claimed by one
  worker with an owner token (ADR-263).
- ``mail_analysis_items``: one row per mail of the inbox of ONE mailbox, named by its
  provider and by the account that fetched it (``core.content_source.content_source_binding``):
  a row of another mailbox is never shown nor acted on, and the same provider id read through
  another account is another mail. A row lives while its mail is in that inbox — a row whose
  mail is no longer found is marked left, hidden, and purged after a grace period: a provider's
  empty answer costs no second analysis, nor does a mail moved out and back where the provider
  keeps its id (Gmail; Graph and IMAP give a moved mail a new one). Its words —
  who wrote, the subject, the analysis — rest encrypted; what decides the order and the
  counts (the classification and its dates) is plain, so the panel sorts and counts without
  decrypting a row it does not show. A row is claimed before a model is asked and settled
  conditioned on its claim; a row the person removed, or one of LIA's own command e-mails
  set aside, keeps no words.
- ``mail_analysis_sender_rules``: the category the person gave a sender, found by a keyed
  digest of the address (the address itself rests encrypted, for the list of rules).

Enums are stored by VALUE (``values_callable``), the vocabulary the API speaks. The provider
is the connectors' own vocabulary, held by the code and left unconstrained here: a connector
type added later needs no migration of these tables.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import MAIL_ANALYSIS_ERROR_CODE_MAX_LENGTH
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.vocabulary import (
    MailAnalysisStatus,
    MailCategory,
    MailNature,
    MailPriority,
)
from src.infrastructure.database.models import Base, BaseModel, TimestampMixin

#: A SHA-256 or HMAC-SHA256 digest written in hexadecimal.
_HEX_DIGEST_LENGTH = 64
#: The connectors' type column's own bound.
_PROVIDER_LENGTH = 50


def _by_value(enum: type[Enum], name: str, *, length: int = 16, check: bool = True) -> SAEnum:
    return SAEnum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=check,
        length=length,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class MailAnalysisPreferences(TimestampMixin, Base):
    """A person's switch of the inbox analysis, and the state of the mailbox read."""

    __tablename__ = "mail_analysis_preferences"
    __table_args__ = (
        CheckConstraint("sync_failures >= 0", name="ck_mail_analysis_preferences_failures"),
        CheckConstraint(
            "(sync_claim_token IS NULL) = (sync_claimed_at IS NULL)",
            name="ck_mail_analysis_preferences_claim",
        ),
        # An analysis turned on knows where it starts: a missing date never means « all ».
        CheckConstraint(
            "NOT enabled OR since_on IS NOT NULL", name="ck_mail_analysis_preferences_start"
        ),
        # The sweep's pages: the people whose analysis is on.
        Index("ix_mail_analysis_preferences_enabled", "user_id", postgresql_where=text("enabled")),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    #: The first day the analysis covers, in the person's zone: the day they turned it on.
    since_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: The person asked for the whole inbox — its newest mails, up to the bound — once shown
    #: how many mails that is and what it would cost.
    whole_inbox: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    #: When the person stopped the analysis under way: a run finishes the mails it holds and
    #: claims no other until they resume it; the mailbox is still read. NULL: it runs.
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Whether the beginning of a document's text is read with its mail (text only).
    attachment_text_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    #: When a read of the mailbox was last asked for (a push, the screen opened, the switch).
    sync_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: When a read of the mailbox last succeeded.
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: The last read left new mails for the next one (its bound): that read is due at once.
    more_to_read: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    sync_claim_token: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    sync_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Reads failed in a row since the last one that succeeded.
    sync_failures: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    #: Why the last read failed: a code, never a message.
    sync_error_code: Mapped[str | None] = mapped_column(
        String(MAIL_ANALYSIS_ERROR_CODE_MAX_LENGTH), nullable=True
    )


class MailAnalysisItem(BaseModel):
    """One mail of the inbox of one mailbox, and where its analysis stands."""

    __tablename__ = "mail_analysis_items"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "provider",
            "source_binding",
            "message_id",
            name="uq_mail_analysis_items_message",
        ),
        CheckConstraint("attempts >= 0", name="ck_mail_analysis_items_attempts"),
        CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)", name="ck_mail_analysis_items_claim"
        ),
        # A row shown says who wrote and what about; a row the person removed, or one of LIA's
        # command e-mails set aside, keeps none of their words nor anything said of them.
        CheckConstraint(
            "(status IN ('dismissed', 'set_aside')) = (header_encrypted IS NULL)",
            name="ck_mail_analysis_items_header",
        ),
        CheckConstraint(
            "status NOT IN ('dismissed', 'set_aside') OR analysis_encrypted IS NULL",
            name="ck_mail_analysis_items_wordless",
        ),
        # The executor's reads: the rows of one mailbox whose step is due, and the rows left.
        Index(
            "ix_mail_analysis_items_due",
            "user_id",
            "provider",
            "source_binding",
            "next_attempt_at",
            postgresql_where=text("status IN ('pending', 'sorted') AND left_at IS NULL"),
        ),
        Index(
            "ix_mail_analysis_items_left_at",
            "left_at",
            postgresql_where=text("left_at IS NOT NULL"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[ConnectorType] = mapped_column(
        _by_value(
            ConnectorType, "mail_analysis_item_provider", length=_PROVIDER_LENGTH, check=False
        ),
        nullable=False,
    )
    #: ``content_source_binding`` of the client that read the mail ("" when it names none).
    source_binding: Mapped[str] = mapped_column(String(_HEX_DIGEST_LENGTH), nullable=False)
    #: The provider's id of the mail (an IMAP id carries its folder).
    message_id: Mapped[str] = mapped_column(Text, nullable=False)
    thread_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: A keyed digest of the sender's address: the rules and the grouped acts find it.
    sender_digest: Mapped[str] = mapped_column(String(_HEX_DIGEST_LENGTH), nullable=False)
    #: Who wrote and the subject, encrypted; none on a row removed or set aside.
    header_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[MailAnalysisStatus] = mapped_column(
        _by_value(MailAnalysisStatus, "mail_analysis_item_status"),
        default=MailAnalysisStatus.PENDING,
        server_default=MailAnalysisStatus.PENDING.value,
        nullable=False,
    )
    #: Calls asked for the due step and failed, since it became due.
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    #: Not before this instant: a backoff, or a ceiling reached.
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Why the last call failed or did not run: a code, never a message.
    error_code: Mapped[str | None] = mapped_column(
        String(MAIL_ANALYSIS_ERROR_CODE_MAX_LENGTH), nullable=True
    )
    claim_token: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    nature: Mapped[MailNature | None] = mapped_column(
        _by_value(MailNature, "mail_analysis_item_nature"), nullable=True
    )
    priority: Mapped[MailPriority | None] = mapped_column(
        _by_value(MailPriority, "mail_analysis_item_priority"), nullable=True
    )
    #: The date the mail asks something by, in the reader's zone.
    deadline_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: The day of the appointment the mail sets or moves, in the reader's zone.
    event_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: The day that appointment had before the mail moved or cancelled it.
    event_was_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: The category the person gave this mail, directly or through a rule on its sender.
    person_category: Mapped[MailCategory | None] = mapped_column(
        _by_value(MailCategory, "mail_analysis_item_person_category"), nullable=True
    )
    #: What the sort and the brief said, encrypted.
    analysis_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: When the mail was analysed: its sort written, once (a later brief keeps it). What the
    #: panel says the analysis did today, beside what it cost.
    sorted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: When the mail was seen answered: the row is shown until the end of that day.
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: When a read of the mailbox no longer found the mail where the row was: hidden, never
    #: analysed, given back as it was if the mail comes back, purged after a grace period.
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MailAnalysisSenderRule(BaseModel):
    """The category a person gave one sender, applied to every mail that sender writes."""

    __tablename__ = "mail_analysis_sender_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "sender_digest", name="uq_mail_analysis_sender_rules_sender"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    sender_digest: Mapped[str] = mapped_column(String(_HEX_DIGEST_LENGTH), nullable=False)
    #: The sender's address, encrypted, for the list of rules.
    sender_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[MailCategory] = mapped_column(
        _by_value(MailCategory, "mail_analysis_sender_rule_category"), nullable=False
    )

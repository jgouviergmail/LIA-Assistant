"""Where a record of the Tools came from: the mail an event, a task or a reminder was created or
changed from (the « Source » badge, 2026-11-25).

LIA's own record, never the provider's: Google Tasks takes no link through its API, so a field of
the provider would make the badge uneven between providers. A row names:

- the account (CASCADE) and the record — its kind, its container (a calendar, a task list; empty
  for a reminder) and its id at its provider. A reminder is LIA's own row: its id is also a
  foreign key, CASCADE, so a reminder gone takes its sources with it; an event or a task deleted
  at its provider leaves a row nothing shows, since nothing shows that record any more;
- the act: the record was created from the mail, or changed from it;
- the mail: its provider and the account that read it (``content_source_binding``) — a mail is
  found again only in that mailbox —, its id there, its ``Message-ID`` (the way back when a move
  gave it another id) and when it arrived; who wrote it and its subject, a third party's words,
  rest encrypted (``encrypt_data``) and are read back only to be shown.

One row per record and mail: changed twice from one mail, its time moves.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum, StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.domains.connectors.models import ConnectorType
from src.infrastructure.database.models import BaseModel

#: A SHA-256 digest written in hexadecimal (``content_source_binding``).
_HEX_DIGEST_LENGTH = 64
#: The connectors' type column's own bound.
_PROVIDER_LENGTH = 50


class RecordSourceKind(StrEnum):
    """What kind of record a mail made or changed."""

    EVENT = "event"
    TASK = "task"
    REMINDER = "reminder"


class RecordSourceAct(StrEnum):
    """What the mail did to the record."""

    CREATED = "created"
    MODIFIED = "modified"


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


class RecordSource(BaseModel):
    """One mail a record of the Tools was created or changed from."""

    __tablename__ = "record_sources"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "record_kind",
            "record_container",
            "record_id",
            "mail_provider",
            "mail_binding",
            "mail_message_id",
            name="uq_record_sources_record_mail",
        ),
        # A reminder is LIA's row: its sources leave with it. A FK action deletes the whole row,
        # so no intermediate state ever meets this check (ADR-276).
        CheckConstraint(
            "(record_kind = 'reminder') = (reminder_id IS NOT NULL)",
            name="ck_record_sources_reminder",
        ),
        # The badges of what a screen shows: one record kind, one container, its ids.
        Index(
            "ix_record_sources_record",
            "user_id",
            "record_kind",
            "record_container",
            "record_id",
        ),
        Index("ix_record_sources_reminder_id", "reminder_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    record_kind: Mapped[RecordSourceKind] = mapped_column(
        _by_value(RecordSourceKind, "record_source_kind"), nullable=False
    )
    #: The calendar or the task list holding the record; empty for a reminder.
    record_container: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    #: The record's id at its provider (a reminder's own id, written out).
    record_id: Mapped[str] = mapped_column(Text, nullable=False)
    reminder_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reminders.id", ondelete="CASCADE"), nullable=True
    )
    act: Mapped[RecordSourceAct] = mapped_column(
        _by_value(RecordSourceAct, "record_source_act"), nullable=False
    )
    mail_provider: Mapped[ConnectorType] = mapped_column(
        _by_value(
            ConnectorType, "record_source_mail_provider", length=_PROVIDER_LENGTH, check=False
        ),
        nullable=False,
    )
    #: ``content_source_binding`` of the client that read the mail ("" when it names none).
    mail_binding: Mapped[str] = mapped_column(String(_HEX_DIGEST_LENGTH), nullable=False)
    #: The mail's id in that mailbox when the record was saved (an IMAP id carries its folder).
    mail_message_id: Mapped[str] = mapped_column(Text, nullable=False)
    #: Its RFC 2822 ``Message-ID``: the way back once a move gave it another id.
    mail_rfc_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    mail_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: Who wrote it and its subject, encrypted (``record_sources.MailWords``).
    mail_words_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)


__all__ = ["RecordSource", "RecordSourceAct", "RecordSourceKind"]

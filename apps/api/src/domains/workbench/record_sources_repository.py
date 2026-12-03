"""The sources of the Tools' records, as SQL (``source_models``).

A source is written by ONE statement: the record and the mail name the row, so a second save of
a record from the same mail moves its time and its words, never adds a row — and « created » is
never lost to a later « modified » from the same mail. A screen reads the sources of what it
shows, one kind and one container at a time; a page of mails reads what was created from each
(its marks, 2026-12-02); the way back reads one source, by its id, for its owner alone.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import case, exists, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.connectors.models import ConnectorType
from src.domains.reminders.models import Reminder
from src.domains.workbench.source_models import RecordSource, RecordSourceAct, RecordSourceKind


@dataclass(frozen=True, slots=True)
class RecordKey:
    """A record of the Tools, as its provider names it.

    Attributes:
        kind: An event, a task or a reminder.
        container: Its calendar or its task list; empty for a reminder.
        record_id: Its id (a reminder's own id, written out).
    """

    kind: RecordSourceKind
    container: str
    record_id: str


@dataclass(frozen=True, slots=True)
class MailFacts:
    """What is kept of the mail a record came from.

    Attributes:
        provider: The mailbox's provider.
        binding: The account that read it (``content_source_binding``).
        message_id: Its id there when the record was saved.
        rfc_id: Its ``Message-ID``, when the mailbox gave one.
        received_at: When it arrived, when the mailbox said.
        words_encrypted: Who wrote it and its subject, encrypted.
    """

    provider: ConnectorType
    binding: str
    message_id: str
    rfc_id: str | None
    received_at: datetime | None
    words_encrypted: str | None


class RecordSourceRepository(BaseRepository[RecordSource]):
    """The sources of one account's records."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RecordSource)

    async def record(
        self,
        user_id: UUID,
        key: RecordKey,
        act: RecordSourceAct,
        mail: MailFacts,
        *,
        now: datetime,
    ) -> RecordSource:
        """Write that a record came from a mail, in one statement.

        Args:
            user_id: The account.
            key: The record.
            act: Created from the mail, or changed from it.
            mail: The mail.
            now: The instant the record was saved.

        Returns:
            The source as written (the row that was there, when the record and the mail named
            one, « created » kept).
        """
        reminder_id = UUID(key.record_id) if key.kind is RecordSourceKind.REMINDER else None
        statement = pg_insert(RecordSource).values(
            user_id=user_id,
            record_kind=key.kind,
            record_container=key.container,
            record_id=key.record_id,
            reminder_id=reminder_id,
            act=act,
            mail_provider=mail.provider,
            mail_binding=mail.binding,
            mail_message_id=mail.message_id,
            mail_rfc_id=mail.rfc_id,
            mail_received_at=mail.received_at,
            mail_words_encrypted=mail.words_encrypted,
            created_at=now,
            updated_at=now,
        )
        upsert = statement.on_conflict_do_update(
            constraint="uq_record_sources_record_mail",
            set_={
                # Created from a mail stays so: a later change from the same mail adds nothing.
                "act": case(
                    (RecordSource.act == RecordSourceAct.CREATED, RecordSource.act),
                    else_=statement.excluded.act,
                ),
                "mail_rfc_id": statement.excluded.mail_rfc_id,
                "mail_received_at": statement.excluded.mail_received_at,
                "mail_words_encrypted": statement.excluded.mail_words_encrypted,
                "updated_at": statement.excluded.updated_at,
            },
        ).returning(RecordSource)
        written = await self.db.scalars(upsert.execution_options(populate_existing=True))
        return written.one()

    async def of_records(
        self, user_id: UUID, kind: RecordSourceKind, container: str, record_ids: Sequence[str]
    ) -> list[RecordSource]:
        """The sources of the records a screen shows, each record's oldest first.

        Args:
            user_id: The account.
            kind: The records' kind.
            container: Their calendar or task list; empty for reminders.
            record_ids: Their ids.

        Returns:
            Their sources; a record with none is absent.
        """
        if not record_ids:
            return []
        rows = await self.db.execute(
            select(RecordSource)
            .where(
                RecordSource.user_id == user_id,
                RecordSource.record_kind == kind,
                RecordSource.record_container == container,
                RecordSource.record_id.in_(list(dict.fromkeys(record_ids))),
            )
            .order_by(RecordSource.record_id, RecordSource.created_at, RecordSource.id)
        )
        return list(rows.scalars())

    async def made_from_mails(
        self,
        user_id: UUID,
        mailbox: tuple[ConnectorType, str],
        message_ids: Sequence[str],
        rfc_ids: Sequence[str],
    ) -> list[tuple[str, str | None, RecordSourceKind]]:
        """What was CREATED from these mails of one mailbox: each mail's two names and a kind.

        A record changed from a mail (``modified``) was not made from it. A mail is met by its
        id there, or by its ``Message-ID`` where a move renamed it.

        Args:
            user_id: The account.
            mailbox: The provider and the account (``content_source_binding``) read now.
            message_ids: The mails' ids in that mailbox.
            rfc_ids: Their ``Message-ID``s, where known.

        Returns:
            One row per mail and kind: the mail's id and ``Message-ID`` when the record was
            saved, and the kind.
        """
        if not message_ids and not rfc_ids:
            return []
        provider, binding = mailbox
        met = [RecordSource.mail_message_id.in_(list(dict.fromkeys(message_ids)))]
        if rfc_ids:
            met.append(RecordSource.mail_rfc_id.in_(list(dict.fromkeys(rfc_ids))))
        rows = await self.db.execute(
            select(RecordSource.mail_message_id, RecordSource.mail_rfc_id, RecordSource.record_kind)
            .where(
                RecordSource.user_id == user_id,
                RecordSource.mail_provider == provider,
                RecordSource.mail_binding == binding,
                RecordSource.act == RecordSourceAct.CREATED,
                or_(*met),
            )
            .distinct()
        )
        return [(row[0], row[1], row[2]) for row in rows]

    async def reminder_is_theirs(self, user_id: UUID, reminder_id: UUID) -> bool:
        """Whether a reminder is the account's: a source never names another's."""
        held = await self.db.scalar(
            select(exists().where(Reminder.id == reminder_id, Reminder.user_id == user_id))
        )
        return bool(held)

    async def owned(self, user_id: UUID, source_id: UUID) -> RecordSource | None:
        """One source, when it is the account's.

        Args:
            user_id: The account.
            source_id: The source.

        Returns:
            The source, or None — another account's is never found.
        """
        rows = await self.db.execute(
            select(RecordSource).where(
                RecordSource.id == source_id, RecordSource.user_id == user_id
            )
        )
        return rows.scalar_one_or_none()


__all__ = ["MailFacts", "RecordKey", "RecordSourceRepository"]

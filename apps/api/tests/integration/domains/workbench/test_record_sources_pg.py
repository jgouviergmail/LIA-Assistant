"""The sources of the Tools' records on PostgreSQL (``record_sources_repository``).

What must hold: one row per record and mail — a second save from the same mail moves its time,
never adds a row, and « created » is never lost to a later « modified »; a screen reads the
sources of the records it shows, one kind and one container, oldest first; another account's
source is never found; a reminder gone takes its sources with it, and so does the account.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.models import ConnectorType
from src.domains.reminders.models import Reminder
from src.domains.users.models import User
from src.domains.workbench.record_sources_repository import (
    MailFacts,
    RecordKey,
    RecordSourceRepository,
)
from src.domains.workbench.source_models import RecordSource, RecordSourceAct, RecordSourceKind

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
EVENT = RecordKey(RecordSourceKind.EVENT, "primary", "ev-1")


def _mail(message_id: str = "18f0", *, words: str | None = "sealed") -> MailFacts:
    return MailFacts(
        provider=ConnectorType.GOOGLE_GMAIL,
        binding="a" * 64,
        message_id=message_id,
        rfc_id=f"<{message_id}@example.com>",
        received_at=NOW - timedelta(hours=2),
        words_encrypted=words,
    )


async def _account(db: AsyncSession) -> UUID:
    identity = uuid4()
    db.add(User(id=identity, email=f"o-{identity}@example.test", full_name="Owner", is_active=True))
    await db.flush()
    return identity


async def _reminder(db: AsyncSession, owner: UUID) -> UUID:
    reminder = Reminder(
        user_id=owner,
        content="Acheter des fleurs",
        original_message="acheter des fleurs",
        recurrence={
            "freq": "once",
            "interval": 1,
            "anchor_date": "2026-12-05",
            "times": {"mode": "at", "at": [{"hour": 9, "minute": 0}]},
        },
        trigger_at=NOW + timedelta(days=10),
        user_timezone="UTC",
    )
    db.add(reminder)
    await db.flush()
    return reminder.id


async def _rows(db: AsyncSession, owner: UUID) -> int:
    return int(await db.scalar(select(func.count()).where(RecordSource.user_id == owner)) or 0)


@pytest.mark.asyncio
async def test_one_row_per_record_and_mail_created_never_lost(db_session: AsyncSession) -> None:
    owner = await _account(db_session)
    repository = RecordSourceRepository(db_session)

    first = await repository.record(owner, EVENT, RecordSourceAct.CREATED, _mail(), now=NOW)
    first_id = first.id
    later = NOW + timedelta(hours=1)
    again = await repository.record(
        owner, EVENT, RecordSourceAct.MODIFIED, _mail(words="resealed"), now=later
    )

    assert again.id == first_id and await _rows(db_session, owner) == 1
    # What the statement wrote, as it wrote it: « created » kept, the words and the time moved.
    assert (again.act, again.mail_words_encrypted) == (RecordSourceAct.CREATED, "resealed")
    assert (again.created_at, again.updated_at) == (NOW, later)


@pytest.mark.asyncio
async def test_a_change_from_another_mail_is_another_source(db_session: AsyncSession) -> None:
    owner = await _account(db_session)
    repository = RecordSourceRepository(db_session)

    await repository.record(owner, EVENT, RecordSourceAct.CREATED, _mail("m1"), now=NOW)
    await repository.record(
        owner, EVENT, RecordSourceAct.MODIFIED, _mail("m2"), now=NOW + timedelta(days=1)
    )

    found = await repository.of_records(owner, RecordSourceKind.EVENT, "primary", ["ev-1"])
    assert [(row.mail_message_id, row.act) for row in found] == [
        ("m1", RecordSourceAct.CREATED),
        ("m2", RecordSourceAct.MODIFIED),
    ]


@pytest.mark.asyncio
async def test_a_screen_reads_its_kind_its_container_and_its_account_alone(
    db_session: AsyncSession,
) -> None:
    owner, stranger = await _account(db_session), await _account(db_session)
    repository = RecordSourceRepository(db_session)
    task = RecordKey(RecordSourceKind.TASK, "list-1", "ev-1")
    elsewhere = RecordKey(RecordSourceKind.EVENT, "work", "ev-1")
    mine = (await repository.record(owner, EVENT, RecordSourceAct.CREATED, _mail(), now=NOW)).id
    await repository.record(owner, task, RecordSourceAct.CREATED, _mail(), now=NOW)
    await repository.record(owner, elsewhere, RecordSourceAct.CREATED, _mail(), now=NOW)
    theirs = (
        await repository.record(stranger, EVENT, RecordSourceAct.CREATED, _mail(), now=NOW)
    ).id

    found = await repository.of_records(owner, RecordSourceKind.EVENT, "primary", ["ev-1", "x"])

    assert [row.id for row in found] == [mine]
    assert await repository.of_records(owner, RecordSourceKind.EVENT, "primary", []) == []
    assert (await repository.owned(owner, mine)) is not None
    assert await repository.owned(owner, theirs) is None


@pytest.mark.asyncio
async def test_a_reminder_gone_takes_its_sources_and_so_does_the_account(
    db_session: AsyncSession,
) -> None:
    owner = await _account(db_session)
    repository = RecordSourceRepository(db_session)
    reminder = await _reminder(db_session, owner)
    assert await repository.reminder_is_theirs(owner, reminder)
    assert not await repository.reminder_is_theirs(await _account(db_session), reminder)
    key = RecordKey(RecordSourceKind.REMINDER, "", str(reminder))
    await repository.record(owner, key, RecordSourceAct.CREATED, _mail(), now=NOW)
    await repository.record(owner, EVENT, RecordSourceAct.CREATED, _mail(), now=NOW)

    await db_session.execute(delete(Reminder).where(Reminder.id == reminder))
    assert await _rows(db_session, owner) == 1

    await db_session.execute(delete(User).where(User.id == owner))
    assert await _rows(db_session, owner) == 0


@pytest.mark.asyncio
async def test_a_reminder_source_needs_its_reminder(db_session: AsyncSession) -> None:
    owner = await _account(db_session)
    db_session.add(
        RecordSource(
            user_id=owner,
            record_kind=RecordSourceKind.REMINDER,
            record_container="",
            record_id=str(uuid4()),
            reminder_id=None,
            act=RecordSourceAct.CREATED,
            mail_provider=ConnectorType.GOOGLE_GMAIL,
            mail_binding="a" * 64,
            mail_message_id="18f0",
        )
    )
    with pytest.raises(IntegrityError, match="ck_record_sources_reminder"):
        await db_session.flush()

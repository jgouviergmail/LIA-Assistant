"""What the account exchanged through LIA's mailbox, when the account leaves or asks for it.

On real PostgreSQL (spec 2026-12-23, §5): the account's deletion removes the rows of what
arrived and of what LIA sent, another account's stay; and the account's export carries
both tables, without the server's own fencing of a turn.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import CursorResult, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.account_export import builder
from src.domains.lia_mailbox.models import (
    LiaMailboxMessage,
    LiaMailboxSent,
    ReceivedStatus,
    SentKind,
)
from src.domains.lia_mailbox.repository import (
    LiaMailboxMessageRepository,
    LiaMailboxSentRepository,
)
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
#: What the server keeps of a turn's claim: its own fencing, never the person's data.
_CLAIM_COLUMNS = ("claim_token", "claimed_at", "worker_boot_id", "liveness_attested")


async def _exchanged(db: AsyncSession, user_id: UUID) -> None:
    """File an e-mail LIA sent, the person's reply to it, and an e-mail set aside."""
    sent_id = await LiaMailboxSentRepository(db).claim(
        user_id, kind=SentKind.QUESTION, rfc_message_id=f"<q-{user_id.hex}@example.org>", now=NOW
    )
    received = LiaMailboxMessageRepository(db)
    await received.record_received(
        user_id,
        gmail_message_id="reply",
        gmail_thread_id="thread-1",
        received_at=NOW,
        status=ReceivedStatus.PENDING,
        now=NOW,
        answers_sent_id=sent_id,
    )
    await received.record_received(
        user_id,
        gmail_message_id="stranger",
        gmail_thread_id="thread-2",
        received_at=NOW,
        status=ReceivedStatus.DISCARDED,
        now=NOW,
        reason="not_owner_address",
    )


async def _person(db: AsyncSession) -> UUID:
    person = User(
        id=uuid4(),
        email=f"person-{uuid4().hex}@example.org",
        full_name="Fictional account owner",
        is_active=True,
        is_verified=True,
        timezone="UTC",
    )
    db.add(person)
    await db.flush()
    return person.id


async def _kept(db: AsyncSession, user_id: UUID) -> tuple[int, int]:
    received = await db.scalar(
        select(func.count())
        .select_from(LiaMailboxMessage)
        .where(LiaMailboxMessage.user_id == user_id)
    )
    sent = await db.scalar(
        select(func.count()).select_from(LiaMailboxSent).where(LiaMailboxSent.user_id == user_id)
    )
    return int(received or 0), int(sent or 0)


async def test_the_account_s_deletion_removes_what_it_exchanged(
    async_session: AsyncSession,
) -> None:
    person, bystander = await _person(async_session), await _person(async_session)
    await _exchanged(async_session, person)
    await _exchanged(async_session, bystander)
    await async_session.flush()

    purged: dict[str, int] = {}
    for name, statement in build_purge_statements(person):
        result = await async_session.execute(statement)
        assert isinstance(result, CursorResult)
        purged[name] = result.rowcount

    assert (purged["lia_mailbox_messages"], purged["lia_mailbox_sent"]) == (2, 1)
    assert await _kept(async_session, person) == (0, 0)
    assert await _kept(async_session, bystander) == (2, 1)


def test_the_account_s_deletion_removes_the_connector_before_what_its_sweep_writes() -> None:
    """A sweep records only while its connector exists (``hold_connection``): once the
    connector is gone nothing more is written, so what is purged after it stays purged."""
    order = [name for name, _ in build_purge_statements(uuid4())]

    assert (
        order.index("connectors")
        < order.index("lia_mailbox_messages")
        < order.index("lia_mailbox_sent")
    )


def _on(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """The export's builder reads the test database, committing like its door."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    monkeypatch.setattr(builder, "get_db_context", session)


async def test_the_export_carries_what_arrived_without_the_claim_of_its_turn(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await _exchanged(db, owner)
        # A turn is running for the person's reply: the row holds a claim.
        claimed = await LiaMailboxMessageRepository(db).claim_next(owner, token=uuid4(), now=NOW)
        assert claimed is not None and claimed.claim_token is not None
        await db.commit()
    _on(async_engine, monkeypatch)

    rows = [row async for row in builder._iter_table_rows("lia_mailbox_messages", owner)]

    by_id = {row["gmail_message_id"]: row for row in rows}
    assert set(by_id) == {"reply", "stranger"}
    assert (by_id["stranger"]["status"], by_id["stranger"]["reason"]) == (
        ReceivedStatus.DISCARDED,
        "not_owner_address",
    )
    assert by_id["reply"]["status"] == ReceivedStatus.RUNNING
    for row in rows:
        for withheld in _CLAIM_COLUMNS:
            assert withheld not in row


async def test_the_export_carries_what_lia_sent(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await _exchanged(db, owner)
        await db.commit()
    _on(async_engine, monkeypatch)

    (row,) = [row async for row in builder._iter_table_rows("lia_mailbox_sent", owner)]

    assert (row["kind"], row["rfc_message_id"]) == (
        SentKind.QUESTION,
        f"<q-{owner.hex}@example.org>",
    )


def test_both_tables_are_among_what_an_export_carries() -> None:
    assert {"lia_mailbox_messages", "lia_mailbox_sent"} <= set(builder.exportable_tables())

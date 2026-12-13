"""The reply instant's backfill, run on a real PostgreSQL.

The revision's own ``downgrade`` then ``upgrade`` run through an Alembic
``Operations`` context bound to the test's connection: the schema starts at head
(built from the models), the downgrade takes the column away, notifications and
their discussions are written the way they were before it existed, and the
upgrade must read each answer from the discussion — the same reading the turn
applies from now on (``heartbeat.engagement.note_reply``), which is what makes
the two agree on a row.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "alembic"
    / "versions"
    / "2026_12_08_1000-5e1c8a3f9b74_heartbeat_reply_instant.py"
)
SENT = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
ANSWERED = SENT + timedelta(minutes=7)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("heartbeat_reply_instant", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _migrate(session: AsyncSession, step: Callable[[], None]) -> None:
    def _run(sync_session: Any) -> None:
        context = MigrationContext.configure(sync_session.connection())
        with Operations.context(context):
            step()

    await session.run_sync(_run)


async def _sent_before_the_column(session: AsyncSession, user_id: UUID) -> UUID:
    """One notification row, written with the columns the table had before."""
    notification_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO heartbeat_notifications "
            "(id, created_at, user_id, run_id, content, content_hash, sources_used) "
            "VALUES (:id, :at, :u, :run, 'A notification.', :hash, '[]')"
        ),
        {
            "id": notification_id,
            "at": SENT,
            "u": user_id,
            "run": f"proactive_heartbeat_{notification_id.hex}",
            "hash": "0" * 64,
        },
    )
    return notification_id


async def _discussion_with(
    session: AsyncSession,
    user_id: UUID,
    notification_id: UUID,
    following: list[dict[str, Any]],
    *,
    card_target: str | None = None,
) -> None:
    """A discussion holding the notification's card, then ``following`` in order."""
    conversation = Conversation(user_id=user_id)
    session.add(conversation)
    await session.flush()
    session.add(
        ConversationMessage(
            conversation_id=conversation.id,
            role="assistant",
            content="A notification.",
            message_metadata={
                "type": "proactive_heartbeat",
                "target_id": card_target or str(notification_id),
            },
            created_at=SENT,
        )
    )
    for position, row in enumerate(following, start=1):
        session.add(
            ConversationMessage(
                conversation_id=conversation.id,
                role=row.get("role", "user"),
                content="words",
                message_metadata=row.get("metadata"),
                hidden=row.get("hidden", False),
                created_at=row.get("at", ANSWERED + timedelta(minutes=position)),
            )
        )
    await session.flush()


async def _replied_at(session: AsyncSession, notification_id: UUID) -> datetime | None:
    return (
        await session.execute(
            text("SELECT replied_at FROM heartbeat_notifications WHERE id = :id"),
            {"id": notification_id},
        )
    ).scalar_one()


#: What followed the card in its discussion, and whether that is an answer.
CASES: dict[str, tuple[list[dict[str, Any]], bool]] = {
    "the person wrote next": ([{"at": ANSWERED}], True),
    "a hidden run stands between": (
        [
            {"role": "assistant", "hidden": True, "at": SENT + timedelta(minutes=2)},
            {"at": ANSWERED},
        ],
        True,
    ),
    "nothing followed": ([], False),
    "LIA spoke next": ([{"role": "assistant"}, {"at": ANSWERED + timedelta(hours=1)}], False),
    "a routine's instruction": ([{"metadata": {"is_automated_source": True}}], False),
    "an approval of a pending card": ([{"metadata": {"hitl_response": True}}], False),
    "a voice-only exchange": ([{"metadata": {"type": "live_turn"}}], False),
}


async def _account(session: AsyncSession) -> UUID:
    """One account per case: an account holds a single Main discussion."""
    user = User(
        email=f"reply-{uuid4().hex[:12]}@example.com",
        hashed_password="x" * 60,
        is_active=True,
        is_verified=True,
    )
    session.add(user)
    await session.flush()
    return UUID(str(user.id))


async def test_each_notification_takes_its_answer_from_its_discussion(
    db_session: AsyncSession,
) -> None:
    owners = {name: await _account(db_session) for name in (*CASES, "orphan")}
    await _migrate(db_session, MIGRATION.downgrade)

    sent: dict[str, UUID] = {}
    for name, (following, _) in CASES.items():
        sent[name] = await _sent_before_the_column(db_session, owners[name])
        await _discussion_with(db_session, owners[name], sent[name], following)
    # A card archived before the row id travelled with it: it names no row.
    orphan = await _sent_before_the_column(db_session, owners["orphan"])
    await _discussion_with(
        db_session, owners["orphan"], orphan, [{"at": ANSWERED}], card_target="heartbeat_3fa9c1"
    )

    await _migrate(db_session, MIGRATION.upgrade)

    for name, (_, answered) in CASES.items():
        replied_at = await _replied_at(db_session, sent[name])
        assert (replied_at is not None) is answered, name
        if answered:
            assert replied_at == ANSWERED, name
    assert await _replied_at(db_session, orphan) is None

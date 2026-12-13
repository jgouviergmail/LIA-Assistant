"""The second ADR-407 transition, run on a real PostgreSQL.

The revision's own ``downgrade`` then ``upgrade`` run through an Alembic ``Operations``
context bound to the test's connection: the schema starts at head (built from the
models), the downgrade restores the columns the former code wrote, a notification is
written the way that code wrote it, and the upgrade must keep it whole — its message,
its verdict — remembering the addresses its message linked, and leave the unread
embedding behind.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.interests.sources import build_sources_block
from src.domains.interests.stories import interest_story, story_item_key
from src.domains.shared.web_articles import canonical_url
from src.domains.users.models import User
from tests.helpers.alembic_migrations import load_migration

pytestmark = pytest.mark.integration

MIGRATION = load_migration("2026_12_08_1100-e9b2d4a7c1f6_interest_stories_told.py")
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)


async def _migrate(session: AsyncSession, step: Callable[[], None]) -> None:
    def _run(sync_session: Any) -> None:
        context = MigrationContext.configure(sync_session.connection())
        with Operations.context(context):
            step()

    await session.run_sync(_run)


async def _columns(session: AsyncSession, table: str) -> set[str]:
    rows = await session.execute(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = :table"),
        {"table": table},
    )
    return {row[0] for row in rows}


async def _owner(session: AsyncSession) -> UUID:
    user = User(
        email=f"told-{uuid4().hex[:10]}@example.com",
        hashed_password="x" * 60,
        is_active=True,
        is_verified=True,
    )
    session.add(user)
    await session.flush()
    return user.id


async def test_a_notification_written_before_keeps_everything_but_its_embedding(
    db_session: AsyncSession,
) -> None:
    owner = await _owner(db_session)
    await _migrate(db_session, MIGRATION.downgrade)
    assert "content_embedding" in await _columns(db_session, "interest_notifications")
    assert "story_keys" not in await _columns(db_session, "interest_notifications")
    assert "last_searched_at" not in await _columns(db_session, "user_interests")

    interest, notification = uuid4(), uuid4()
    await db_session.execute(
        text(
            "INSERT INTO user_interests (id, user_id, topic, category, positive_signals, "
            "negative_signals, status, last_mentioned_at, created_at, updated_at) "
            "VALUES (:id, :owner, 'oceans', 'science', 3, 0, 'active', :now, :now, :now)"
        ),
        {"id": interest, "owner": owner, "now": NOW},
    )
    await db_session.execute(
        text(
            "INSERT INTO interest_notifications (id, user_id, interest_id, run_id, content, "
            "content_hash, content_embedding, source, user_feedback, created_at) "
            "VALUES (:id, :owner, :interest, :run, 'What was said.', :hash, "
            "ARRAY[0.1, 0.2]::double precision[], 'brave', 'thumbs_up', :now)"
        ),
        {
            "id": notification,
            "owner": owner,
            "interest": interest,
            "run": f"run-{uuid4().hex}",
            "hash": "a" * 64,
            "now": NOW,
        },
    )

    await _migrate(db_session, MIGRATION.upgrade)

    assert "content_embedding" not in await _columns(db_session, "interest_notifications")
    kept = (
        await db_session.execute(
            text(
                "SELECT content, user_feedback, source, story_keys "
                "FROM interest_notifications WHERE id = :id"
            ),
            {"id": notification},
        )
    ).one()
    # A message that linked nothing remembers nothing.
    assert tuple(kept) == ("What was said.", "thumbs_up", "brave", [])
    searched = (
        await db_session.execute(
            text("SELECT last_searched_at FROM user_interests WHERE id = :id"), {"id": interest}
        )
    ).scalar_one()
    assert searched is None


async def test_what_older_notifications_linked_is_remembered_from_the_first_day(
    db_session: AsyncSession,
) -> None:
    """The memory does not start empty: the addresses sent messages linked are kept.

    Only the address is known of an older message (its headline was never stored), and
    it is kept under the key a search of that article computes today.
    """
    owner = await _owner(db_session)
    await _migrate(db_session, MIGRATION.downgrade)
    linked = "https://www.Example.org/eruption?utm_source=feed&id=7"
    other = "https://example.net/b_(c)"
    contents = {
        "linked": "What was said.\n\nIts detail." + build_sources_block([linked, other], "fr", 3),
        "unlinked": "What was said, with no source.",
        "no_message": None,
    }
    ids = {name: uuid4() for name in contents}
    for name, content in contents.items():
        await db_session.execute(
            text(
                "INSERT INTO interest_notifications (id, user_id, interest_id, run_id, content, "
                "content_hash, source, created_at) "
                "VALUES (:id, :owner, NULL, :run, :content, :hash, 'brave', :now)"
            ),
            {
                "id": ids[name],
                "owner": owner,
                "run": f"run-{uuid4().hex}",
                "content": content,
                "hash": "b" * 64,
                "now": NOW,
            },
        )

    await _migrate(db_session, MIGRATION.upgrade)

    kept = {
        name: (
            await db_session.execute(
                text("SELECT story_keys FROM interest_notifications WHERE id = :id"),
                {"id": row_id},
            )
        ).scalar_one()
        for name, row_id in ids.items()
    }
    expected = [story_item_key(canonical_url(url, url) or "") for url in (linked, other)]
    assert kept == {"linked": expected, "unlinked": [], "no_message": []}
    # The article, found again by a search, is the one already told.
    found_again = interest_story(
        url=linked, title="An eruption", summary="", outlet="", published_at=NOW, found_at=NOW
    )
    assert found_again is not None and found_again.item_key in kept["linked"]

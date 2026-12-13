"""The ADR-407 data transition, run on a real PostgreSQL.

The revision's own ``downgrade`` then ``upgrade`` run through an Alembic
``Operations`` context bound to the test's connection: the schema starts at head
(built from the models), so the downgrade takes the column away, rows are written
the way the code before it wrote them, and the upgrade must bound the counts the
way ``feedback_policy.bounded_evidence`` does (the SQL is its twin: the two must
agree row for row) and recover the last thumbs-up from the audit trail.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.interests.feedback_policy import bounded_evidence
from src.domains.users.models import User
from tests.helpers.alembic_migrations import load_migration

pytestmark = pytest.mark.integration

MIGRATION = load_migration("2026_12_08_0300-c4a8e1f0b7d2_interest_score_follows_reactions.py")
CAP: int = MIGRATION._EVIDENCE_CAP
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
#: The largest count the column holds: a value typed by hand had no upper bound.
INT4_MAX = 2_147_483_647


async def _migrate(session: AsyncSession, step: Callable[[], None]) -> None:
    def _run(sync_session: Any) -> None:
        context = MigrationContext.configure(sync_session.connection())
        with Operations.context(context):
            step()

    await session.run_sync(_run)


async def _owner(session: AsyncSession) -> UUID:
    user = User(
        email=f"score-{uuid4().hex[:10]}@example.com",
        hashed_password="x" * 60,
        is_active=True,
        is_verified=True,
    )
    session.add(user)
    await session.flush()
    return user.id


async def _interest(session: AsyncSession, owner: UUID, positive: int, negative: int) -> UUID:
    """A row as the code before the revision wrote it (no ``last_thumbs_up_at``)."""
    identity = uuid4()
    await session.execute(
        text(
            "INSERT INTO user_interests (id, user_id, topic, category, positive_signals, "
            "negative_signals, status, last_mentioned_at, created_at, updated_at) "
            "VALUES (:id, :owner, :topic, 'science', :positive, :negative, 'active', "
            ":seen, :seen, :seen)"
        ),
        {
            "id": identity,
            "owner": owner,
            "topic": f"topic {identity.hex[:12]}",
            "positive": positive,
            "negative": negative,
            "seen": NOW - timedelta(days=30),
        },
    )
    return identity


async def _verdict(
    session: AsyncSession,
    owner: UUID,
    interest: UUID,
    feedback: str | None,
    *,
    told: datetime,
    answered: datetime | None,
) -> None:
    await session.execute(
        text(
            "INSERT INTO interest_notifications (id, user_id, interest_id, run_id, content_hash, "
            "source, user_feedback, created_at, feedback_at) "
            "VALUES (:id, :owner, :interest, :run, :hash, 'test', :feedback, :told, :answered)"
        ),
        {
            "id": uuid4(),
            "owner": owner,
            "interest": interest,
            "run": f"run-{uuid4().hex}",
            "hash": uuid4().hex * 2,
            "feedback": feedback,
            "told": told,
            "answered": answered,
        },
    )


async def _counts(session: AsyncSession, interest: UUID) -> tuple[int, int]:
    row = (
        await session.execute(
            text("SELECT positive_signals, negative_signals FROM user_interests WHERE id = :id"),
            {"id": interest},
        )
    ).one()
    return int(row[0]), int(row[1])


async def _liked_at(session: AsyncSession, interest: UUID) -> datetime | None:
    return (
        await session.execute(
            text("SELECT last_thumbs_up_at FROM user_interests WHERE id = :id"), {"id": interest}
        )
    ).scalar_one()


@pytest.mark.parametrize(
    ("positive", "negative"),
    [
        (123, 5),  # liked for months: the deaf score the revision exists for
        (16, 30),  # mostly refused
        (0, 400),  # nothing positive left
        (21, 0),  # one unit over the bound
        (250, 250),  # a tie stays a tie
        (7, 14),  # a ratio that rounds
        (INT4_MAX, INT4_MAX),  # typed by hand: must not overflow the statement
        (INT4_MAX, 1),
    ],
)
async def test_counts_above_the_bound_follow_the_policy_row_for_row(
    db_session: AsyncSession, positive: int, negative: int
) -> None:
    owner = await _owner(db_session)
    await _migrate(db_session, MIGRATION.downgrade)
    interest = await _interest(db_session, owner, positive, negative)

    await _migrate(db_session, MIGRATION.upgrade)

    kept = await _counts(db_session, interest)
    assert kept == bounded_evidence(positive, negative, cap=CAP)
    assert sum(kept) == CAP


@pytest.mark.parametrize(("positive", "negative"), [(1, 0), (3, 1), (19, 1), (0, 20)])
async def test_counts_within_the_bound_are_left_alone(
    db_session: AsyncSession, positive: int, negative: int
) -> None:
    owner = await _owner(db_session)
    await _migrate(db_session, MIGRATION.downgrade)
    interest = await _interest(db_session, owner, positive, negative)

    await _migrate(db_session, MIGRATION.upgrade)

    assert await _counts(db_session, interest) == (positive, negative)


async def test_the_last_thumbs_up_is_recovered_from_the_audit_trail(
    db_session: AsyncSession,
) -> None:
    owner = await _owner(db_session)
    await _migrate(db_session, MIGRATION.downgrade)
    liked = await _interest(db_session, owner, 5, 0)
    liked_before_the_stamp = await _interest(db_session, owner, 5, 0)
    refused = await _interest(db_session, owner, 1, 4)
    silent = await _interest(db_session, owner, 1, 0)
    last_like = NOW - timedelta(days=2)
    # Two likes: the later one wins, whatever the order of the tellings.
    await _verdict(
        db_session, owner, liked, "thumbs_up", told=NOW - timedelta(days=9), answered=last_like
    )
    await _verdict(
        db_session,
        owner,
        liked,
        "thumbs_up",
        told=NOW - timedelta(days=4),
        answered=NOW - timedelta(days=3),
    )
    # A later refusal is no sign of interest.
    await _verdict(
        db_session, owner, liked, "thumbs_down", told=NOW - timedelta(days=1), answered=NOW
    )
    # A verdict older than the ``feedback_at`` column: the telling's own date stands in.
    old_telling = NOW - timedelta(days=120)
    await _verdict(
        db_session, owner, liked_before_the_stamp, "thumbs_up", told=old_telling, answered=None
    )
    await _verdict(
        db_session, owner, refused, "thumbs_down", told=NOW - timedelta(days=5), answered=NOW
    )
    await _verdict(db_session, owner, silent, None, told=NOW - timedelta(days=5), answered=None)

    await _migrate(db_session, MIGRATION.upgrade)

    assert await _liked_at(db_session, liked) == last_like
    assert await _liked_at(db_session, liked_before_the_stamp) == old_telling
    assert await _liked_at(db_session, refused) is None
    assert await _liked_at(db_session, silent) is None

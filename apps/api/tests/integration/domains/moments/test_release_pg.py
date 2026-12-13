"""A moment that waits is handed back by the worker that holds it, and by no other.

A due moment refused by a gate that passes — a cooldown, a meeting in progress —
used to be settled « not eligible »: consumed for good, though its own window
still had hours to run (measured 2026-12-08). It is now handed back to
``pending`` and asked again at the next pass (ADR-281 amendment 2026-12-08).

The hand-back is a write on a durable claim, so it obeys the claim's rule: it
is conditioned on the owner token. Only a real server answers that — and the
three things that follow from it:

- **the row comes back claimable**, with no owner left on it;
- **a worker that lost its claim hands back nothing.** Its lease was reclaimed
  and another worker now holds the moment: the late write must match no row,
  or it would take the moment from the worker that is serving it;
- **what was handed back still closes with its window.** Waiting never makes a
  moment outlive the instant it was worth something.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.domains.moments.models import MomentKind, MomentState, ProactiveMoment
from src.domains.moments.repository import MomentCandidate, MomentRepository
from src.domains.users.models import User

pytestmark = pytest.mark.integration

# Anchored on the real clock: every predicate under test compares instants the
# caller passes, so a frozen literal would drift the day it names.
NOW = datetime.now(UTC)
WINDOW = timedelta(hours=3)


@pytest_asyncio.fixture
async def committed(async_engine: Any, test_database_url: str) -> Any:
    """A sessionmaker whose writes really commit, plus its clean-up."""
    engine = create_async_engine(test_database_url, echo=False)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    marker = f"moment_release_{uuid4().hex}@test.local"
    yield maker, marker
    async with maker() as session:
        await session.execute(delete(User).where(User.email == marker))
        await session.commit()
    await engine.dispose()


async def _seed(maker: Any, email: str) -> UUID:
    """One account holding one pending moment, really committed."""
    async with maker() as session:
        user = User(email=email, hashed_password="x", is_active=True, is_verified=True)
        session.add(user)
        await session.flush()
        user_id = UUID(str(user.id))
        await MomentRepository(session).insert_candidates(
            [
                MomentCandidate(
                    user_id=user_id,
                    kind=MomentKind.EVENT_FOLLOWUP.value,
                    source_ref="evt-waits",
                    due_at=NOW,
                    not_after=NOW + WINDOW,
                    payload={"title": "Budget", "score": 3},
                )
            ]
        )
        await session.commit()
        return user_id


async def _claim(maker: Any, user_id: UUID, owner: str, *, now: datetime = NOW) -> Any:
    async with maker() as session:
        claimed = await MomentRepository(session).claim_due(user_id=user_id, now=now, owner=owner)
        await session.commit()
        return claimed


async def _release(maker: Any, moment_id: UUID, owner: str) -> bool:
    async with maker() as session:
        released = await MomentRepository(session).release(moment_id, owner=owner)
        await session.commit()
        return released


async def _row(maker: Any, moment_id: UUID) -> ProactiveMoment:
    async with maker() as session:
        row = await session.get(ProactiveMoment, moment_id)
        assert row is not None
        return row


class TestHandingBack:
    async def test_the_moment_comes_back_claimable_by_the_next_pass(self, committed: Any) -> None:
        maker, marker = committed
        user_id = await _seed(maker, marker)
        claimed = await _claim(maker, user_id, "first-pass")

        assert await _release(maker, claimed.id, "first-pass") is True

        row = await _row(maker, claimed.id)
        assert (row.state, row.claim_owner, row.claimed_at) == (
            MomentState.PENDING.value,
            None,
            None,
        )
        again = await _claim(maker, user_id, "next-pass", now=NOW + timedelta(minutes=5))
        assert again is not None and again.id == claimed.id

    async def test_a_worker_that_lost_its_claim_hands_back_nothing(self, committed: Any) -> None:
        """The lease ran out, the row was reclaimed, another worker is serving it."""
        maker, marker = committed
        user_id = await _seed(maker, marker)
        claimed = await _claim(maker, user_id, "slow-worker")
        async with maker() as session:
            await MomentRepository(session).reclaim_stale(
                now=NOW + timedelta(minutes=30), older_than=timedelta(minutes=15)
            )
            await session.commit()
        await _claim(maker, user_id, "serving-worker", now=NOW + timedelta(minutes=31))

        assert await _release(maker, claimed.id, "slow-worker") is False

        row = await _row(maker, claimed.id)
        assert (row.state, row.claim_owner) == (MomentState.CLAIMED.value, "serving-worker")

    async def test_a_settled_moment_is_never_reopened(self, committed: Any) -> None:
        maker, marker = committed
        user_id = await _seed(maker, marker)
        claimed = await _claim(maker, user_id, "worker")
        async with maker() as session:
            await MomentRepository(session).settle(
                claimed.id, owner="worker", state=MomentState.SERVED, now=NOW
            )
            await session.commit()

        assert await _release(maker, claimed.id, "worker") is False
        assert (await _row(maker, claimed.id)).state == MomentState.SERVED.value

    async def test_what_was_handed_back_still_closes_with_its_window(self, committed: Any) -> None:
        maker, marker = committed
        user_id = await _seed(maker, marker)
        claimed = await _claim(maker, user_id, "worker")
        await _release(maker, claimed.id, "worker")

        async with maker() as session:
            expired = await MomentRepository(session).expire_stale(now=NOW + WINDOW)
            await session.commit()

        assert expired == [MomentKind.EVENT_FOLLOWUP.value]
        assert (await _row(maker, claimed.id)).state == MomentState.EXPIRED.value
        assert await _claim(maker, user_id, "late", now=NOW + WINDOW) is None

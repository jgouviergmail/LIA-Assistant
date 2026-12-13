"""A verdict answers the interest as it left it, and a thumbs-up is a sign of interest (ADR-407).

The route on a real database: what it answers is what the next read shows, a
thumbs-up refreshes the score the decay had worn down, and a thumbs-down refreshes
nothing.
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import INTEREST_FEEDBACK_SIGNAL_WEIGHT
from src.domains.interests.models import UserInterest
from src.domains.interests.repository import InterestRepository
from src.domains.interests.router import submit_feedback
from src.domains.interests.schemas import (
    InterestFeedbackKind,
    InterestFeedbackRequest,
    InterestFeedbackResponse,
)
from src.domains.users.models import User

pytestmark = pytest.mark.integration

#: Long enough without a mention for the decay to show at any configured rate.
_DAYS_UNMENTIONED = 60


async def _fading_interest(session: AsyncSession, owner: User) -> UserInterest:
    """An interest nobody mentioned for a long time, never liked."""
    row = UserInterest(
        id=uuid4(),
        user_id=owner.id,
        topic="Fading topic",
        category="science",
        positive_signals=1,
        negative_signals=0,
        last_mentioned_at=datetime.now(UTC) - timedelta(days=_DAYS_UNMENTIONED),
    )
    session.add(row)
    await session.commit()
    return row


async def _verdict(
    session: AsyncSession, owner: User, row: UserInterest, kind: InterestFeedbackKind
) -> InterestFeedbackResponse:
    with patch("src.domains.habits.presence.record_presence", new_callable=AsyncMock):
        return await submit_feedback(row.id, InterestFeedbackRequest(feedback=kind), owner, session)


async def test_a_thumbs_up_refreshes_the_score_and_the_answer_says_it(
    async_session: AsyncSession, test_user: User
) -> None:
    row = await _fading_interest(async_session, test_user)
    repo = InterestRepository(async_session)
    mentioned = row.last_mentioned_at
    worn = repo.calculate_effective_weight(row)
    assert worn < repo.calculate_weight(row), "the fixture must have decayed, or nothing is proven"

    answer = await _verdict(async_session, test_user, row, "thumbs_up")

    await async_session.refresh(row)
    assert row.last_thumbs_up_at is not None
    assert row.last_mentioned_at == mentioned, "a thumbs-up is not a mention"
    assert row.positive_signals == 1 + INTEREST_FEEDBACK_SIGNAL_WEIGHT
    # The answer is the row the next read shows: its counts, and a score no longer worn.
    assert answer.interest.id == row.id
    assert answer.interest.positive_signals == row.positive_signals
    assert answer.interest.negative_signals == 0
    assert answer.interest.weight == pytest.approx(repo.calculate_weight(row))
    assert answer.interest.weight > worn


async def test_a_thumbs_down_lowers_the_score_and_refreshes_nothing(
    async_session: AsyncSession, test_user: User
) -> None:
    row = await _fading_interest(async_session, test_user)
    repo = InterestRepository(async_session)
    worn = repo.calculate_effective_weight(row)

    answer = await _verdict(async_session, test_user, row, "thumbs_down")

    await async_session.refresh(row)
    assert row.last_thumbs_up_at is None
    assert row.negative_signals == INTEREST_FEEDBACK_SIGNAL_WEIGHT
    assert answer.interest.negative_signals == row.negative_signals
    assert answer.interest.weight < worn
    assert answer.interest.weight == pytest.approx(repo.calculate_effective_weight(row))

"""The score answers to every sign of interest, at every door that writes one (ADR-407).

Measured in production on 2026-12-07: the score decayed from the last mention in
conversation alone, so an interest whose every notification got a thumbs-up read 52 %
after 96 days and was four days from being put to sleep; five were, in one week.
"""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from src.core.config import settings
from src.domains.interests.models import InterestStatus, UserInterest
from src.domains.interests.repository import InterestRepository
from src.infrastructure.scheduler.interest_cleanup import mark_dormant_interests

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)


def _interest(
    *,
    positive: int = 9,
    negative: int = 0,
    mentioned_days_ago: int = 120,
    liked_days_ago: int | None = None,
    status: str = InterestStatus.ACTIVE.value,
) -> UserInterest:
    interest = UserInterest(
        user_id=uuid.uuid4(),
        topic="a subject",
        category="science",
        positive_signals=positive,
        negative_signals=negative,
        status=status,
        last_mentioned_at=NOW - timedelta(days=mentioned_days_ago),
    )
    interest.id = uuid.uuid4()
    if liked_days_ago is not None:
        interest.last_thumbs_up_at = NOW - timedelta(days=liked_days_ago)
    return interest


def _repo() -> InterestRepository:
    return InterestRepository(AsyncMock())


class TestTheLastSign:
    def test_a_thumbs_up_later_than_the_last_mention_is_the_last_sign(self) -> None:
        interest = _interest(mentioned_days_ago=120, liked_days_ago=2)
        assert interest.last_signal_at == NOW - timedelta(days=2)

    def test_a_mention_later_than_the_last_thumbs_up_is_the_last_sign(self) -> None:
        interest = _interest(mentioned_days_ago=1, liked_days_ago=30)
        assert interest.last_signal_at == NOW - timedelta(days=1)

    def test_an_interest_never_liked_reads_its_last_mention(self) -> None:
        interest = _interest(mentioned_days_ago=7)
        assert interest.last_signal_at == interest.last_mentioned_at


class TestTheScoreDoesNotDecayWhileNotificationsAreLiked:
    def test_a_liked_interest_keeps_its_score_without_a_mention(self) -> None:
        repo = _repo()
        ignored = _interest(mentioned_days_ago=120)
        liked = _interest(mentioned_days_ago=120, liked_days_ago=1)

        assert repo.calculate_effective_weight(ignored, now=NOW) < 0.5
        assert repo.calculate_effective_weight(liked, now=NOW) == pytest.approx(
            repo.calculate_weight(liked) * (1 - settings.interest_decay_rate_per_day)
        )

    async def test_a_thumbs_up_stamps_the_last_sign(self) -> None:
        repo = _repo()
        interest = _interest(mentioned_days_ago=120)
        before = datetime.now(UTC)

        await repo.apply_feedback(interest, "thumbs_up")

        assert interest.last_thumbs_up_at is not None
        assert interest.last_thumbs_up_at >= before
        assert repo.calculate_effective_weight(interest) == pytest.approx(
            repo.calculate_weight(interest)
        )

    async def test_a_thumbs_down_lowers_the_score_and_refreshes_nothing(self) -> None:
        repo = _repo()
        interest = _interest(mentioned_days_ago=0)
        before = repo.calculate_effective_weight(interest)

        await repo.apply_feedback(interest, "thumbs_down")

        assert interest.last_thumbs_up_at is None
        assert repo.calculate_effective_weight(interest) < before

    async def test_a_block_refreshes_nothing(self) -> None:
        repo = _repo()
        interest = _interest()
        await repo.apply_feedback(interest, "block")
        assert interest.last_thumbs_up_at is None
        assert interest.status == InterestStatus.BLOCKED.value


class TestDormancyReadsTheLastSign:
    async def test_a_liked_interest_is_not_put_to_sleep(self) -> None:
        """The production case: liked every time, never brought up in conversation."""
        liked = _interest(mentioned_days_ago=150, liked_days_ago=3)
        ignored = _interest(mentioned_days_ago=150)
        repo = _repo()
        rows = AsyncMock()
        repo.db.execute = AsyncMock(return_value=rows)
        rows.scalars = lambda: type("S", (), {"all": lambda self: [liked, ignored]})()

        count = await mark_dormant_interests(
            repo,
            threshold_days=settings.interest_dormant_threshold_days,
            decay_rate=settings.interest_decay_rate_per_day,
            now=NOW,
        )

        assert count == 1
        assert liked.status == InterestStatus.ACTIVE.value
        assert ignored.status == InterestStatus.DORMANT.value

    async def test_a_disliked_interest_falls_asleep_once_its_last_sign_is_old_enough(self) -> None:
        """Thumbs-down lower the score at once; the grace period still counts from the last sign."""
        cap = settings.interest_evidence_cap
        disliked_recently = _interest(positive=2, negative=cap - 2, mentioned_days_ago=3)
        disliked_long_ago = _interest(positive=2, negative=cap - 2, mentioned_days_ago=40)
        repo = _repo()
        rows = AsyncMock()
        repo.db.execute = AsyncMock(return_value=rows)
        rows.scalars = lambda: type(
            "S", (), {"all": lambda self: [disliked_recently, disliked_long_ago]}
        )()

        await mark_dormant_interests(
            repo,
            threshold_days=settings.interest_dormant_threshold_days,
            decay_rate=settings.interest_decay_rate_per_day,
            now=NOW,
        )

        assert disliked_recently.status == InterestStatus.ACTIVE.value
        assert disliked_long_ago.status == InterestStatus.DORMANT.value


class TestEveryWriteDoorKeepsTheMemoryBounded:
    async def test_a_mention_counts_once_and_stays_under_the_cap(self) -> None:
        cap = settings.interest_evidence_cap
        repo = _repo()
        interest = _interest(positive=cap - 4, negative=4)

        await repo.consolidate_on_mention(interest, now=NOW)

        assert interest.positive_signals + interest.negative_signals == cap
        assert interest.positive_signals == cap - 3  # +1 for the mention, one old dislike gone
        assert interest.last_mentioned_at == NOW

    async def test_a_merge_keeps_the_balance_of_both_and_the_latest_signs(self) -> None:
        cap = settings.interest_evidence_cap
        repo = _repo()
        keep = _interest(positive=cap, negative=0, mentioned_days_ago=20, liked_days_ago=9)
        dup = _interest(positive=0, negative=cap, mentioned_days_ago=5, liked_days_ago=2)

        await repo.merge_interests(keep, dup)

        assert (keep.positive_signals, keep.negative_signals) == (cap // 2, cap - cap // 2)
        assert keep.last_mentioned_at == NOW - timedelta(days=5)
        assert keep.last_thumbs_up_at == NOW - timedelta(days=2)

    async def test_counts_typed_by_hand_are_brought_under_the_cap(self) -> None:
        cap = settings.interest_evidence_cap
        repo = _repo()
        interest = _interest(positive=3, negative=1)

        await repo.update(interest, positive_signals=cap * 3, negative_signals=cap)

        assert interest.positive_signals + interest.negative_signals == cap
        assert interest.positive_signals == round(cap * 0.75)

    async def test_a_reactivation_is_the_freshest_sign(self) -> None:
        """An old thumbs-up stays the fact it is; the reactivation is simply later."""
        repo = _repo()
        interest = _interest(
            positive=4, negative=9, liked_days_ago=50, status=InterestStatus.DORMANT.value
        )

        await repo.reactivate(interest, now=NOW)

        assert interest.last_thumbs_up_at == NOW - timedelta(days=50)
        assert interest.last_signal_at == NOW
        assert repo.calculate_effective_weight(interest, now=NOW) == pytest.approx(
            repo.calculate_weight(interest)
        )

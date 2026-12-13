"""What a reaction does to an interest's two counts (ADR-407).

The score a person reads is ``(alpha + positive) / (alpha + beta + positive + negative)``.
Left unbounded, the counts made it deaf: an interest liked sixty times moved from
99 % to 98 % on a thumbs-down. The counts are therefore a bounded memory of the last
reactions; these tests state what that buys, in the terms a person would use.
"""

import pytest

from src.core.config import settings
from src.core.constants import (
    INTEREST_FEEDBACK_SIGNAL_WEIGHT,
    INTEREST_MENTION_SIGNAL_WEIGHT,
)
from src.domains.interests.feedback_policy import (
    bounded_evidence,
    feedback_signal_changes,
    with_evidence,
)
from src.domains.interests.models import InterestStatus

pytestmark = pytest.mark.unit

ACTIVE = InterestStatus.ACTIVE.value


def _score(positive: int, negative: int) -> float:
    alpha, beta = settings.interest_prior_alpha, settings.interest_prior_beta
    return (alpha + positive) / (alpha + beta + positive + negative)


def _saturated(cap: int) -> tuple[int, int]:
    """An interest every reaction to which was a thumbs-up, for as long as the memory holds."""
    return cap, 0


class TestWithEvidence:
    def test_fresh_evidence_is_added_while_there_is_room(self) -> None:
        assert with_evidence(1, 0, likes=2, cap=20) == (3, 0)
        assert with_evidence(3, 0, dislikes=2, cap=20) == (3, 2)

    def test_older_evidence_makes_room_in_proportion(self) -> None:
        """A full memory keeps its balance: both sides shrink by the same factor."""
        assert with_evidence(20, 0, dislikes=2, cap=20) == (18, 2)
        assert with_evidence(10, 10, likes=2, cap=20) == (11, 9)

    def test_the_total_never_passes_the_cap(self) -> None:
        positive, negative = 1, 0
        for step in range(200):
            positive, negative = with_evidence(
                positive,
                negative,
                likes=2 if step % 3 else 0,
                dislikes=0 if step % 3 else 2,
                cap=20,
            )
            assert positive + negative <= 20
            assert positive >= 0 and negative >= 0

    def test_a_streak_of_thumbs_up_erases_old_thumbs_down(self) -> None:
        """Plain rounding left 16 and 4 at 16 and 4 for ever: the contrary side is rounded up."""
        positive, negative = 16, 4
        for _ in range(4):
            positive, negative = with_evidence(positive, negative, likes=2, cap=20)
        assert (positive, negative) == (20, 0)

    def test_a_fresh_sign_larger_than_the_room_left_keeps_only_itself(self) -> None:
        assert with_evidence(3, 1, likes=2, cap=2) == (2, 0)

    def test_counts_over_the_cap_are_brought_back_to_it(self) -> None:
        """A row written before the cap existed, or typed by hand above it."""
        assert bounded_evidence(123, 0, cap=20) == (20, 0)
        assert bounded_evidence(30, 10, cap=20) == (15, 5)
        assert bounded_evidence(5, 2, cap=20) == (5, 2)
        assert bounded_evidence(0, 45, cap=20) == (0, 20)


class TestWhatAPersonSees:
    def test_a_thumbs_down_is_visible_on_a_long_liked_interest(self) -> None:
        """Seven points at least — it was one and a half when the counts were unbounded."""
        cap = settings.interest_evidence_cap
        positive, negative = _saturated(cap)
        after = feedback_signal_changes(positive, negative, ACTIVE, "thumbs_down")
        assert _score(positive, negative) - _score(after[0], after[1]) >= 0.07

    def test_repeated_thumbs_down_put_a_liked_interest_to_sleep(self) -> None:
        """Under the dormancy line (50 %) in at most ten reactions, never in two."""
        positive, negative = _saturated(settings.interest_evidence_cap)
        taps = 0
        while _score(positive, negative) >= 0.5:
            positive, negative, _ = feedback_signal_changes(
                positive, negative, ACTIVE, "thumbs_down"
            )
            taps += 1
            assert taps <= 10
        assert taps >= 3

    def test_thumbs_up_bring_a_disliked_interest_back(self) -> None:
        """The memory is symmetric: what thumbs-down took, thumbs-up give back."""
        positive, negative = 2, settings.interest_evidence_cap - 2
        assert _score(positive, negative) < 0.5
        for _ in range(10):
            positive, negative, _ = feedback_signal_changes(positive, negative, ACTIVE, "thumbs_up")
        assert _score(positive, negative) > 0.7

    @pytest.mark.parametrize(
        ("likes_in_five", "low", "high"),
        [
            (4, 0.85, 0.96),  # mostly liked: stays high
            (3, 0.55, 0.85),  # liked more often than not: above the middle
            (2, 0.15, 0.499),  # disliked more often than not: under the dormancy line
            (1, 0.08, 0.20),  # mostly disliked: at the floor
        ],
    )
    def test_the_score_follows_the_share_of_liked_notifications(
        self, likes_in_five: int, low: float, high: float
    ) -> None:
        """A steady mix of verdicts settles the score on its side of the middle, whatever it was.

        Measured against the exact (non-integer) rule on 2 000 random verdicts: the
        integer rule is its S-shaped twin, the same at 0, 50 and 100 % and at most
        eleven points more decided in between.
        """
        for start in ((1, 0), _saturated(settings.interest_evidence_cap)):
            positive, negative = start
            scores = []
            for step in range(400):
                verdict = "thumbs_up" if step % 5 < likes_in_five else "thumbs_down"
                positive, negative, _ = feedback_signal_changes(positive, negative, ACTIVE, verdict)
                if step >= 200:
                    scores.append(_score(positive, negative))
            assert low <= sum(scores) / len(scores) <= high, start

    def test_verdicts_split_evenly_leave_the_score_in_the_middle(self) -> None:
        positive, negative = _saturated(settings.interest_evidence_cap)
        scores = []
        for step in range(400):
            verdict = "thumbs_up" if step % 2 else "thumbs_down"
            positive, negative, _ = feedback_signal_changes(positive, negative, ACTIVE, verdict)
            if step >= 200:
                scores.append(_score(positive, negative))
        assert 0.42 <= sum(scores) / len(scores) <= 0.62

    def test_a_block_changes_the_status_and_nothing_else(self) -> None:
        assert feedback_signal_changes(7, 3, ACTIVE, "block") == (
            7,
            3,
            InterestStatus.BLOCKED.value,
        )

    def test_a_reaction_weighs_twice_a_mention(self) -> None:
        """The stated model: saying « I like this » is stronger than bringing it up."""
        assert INTEREST_FEEDBACK_SIGNAL_WEIGHT == 2 * INTEREST_MENTION_SIGNAL_WEIGHT
        liked = feedback_signal_changes(1, 0, ACTIVE, "thumbs_up")
        assert liked[0] == 1 + INTEREST_FEEDBACK_SIGNAL_WEIGHT

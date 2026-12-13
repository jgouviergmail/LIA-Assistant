"""What a sign of interest does to an interest's two counts — one policy for previews and persistence.

The score a person reads is the mean of a Beta posterior over two counts. Left
unbounded, those counts made the score deaf: measured in production on 2026-12-07, an
interest liked sixty times read 99 % and a thumbs-down moved it to 98 %. The counts are
therefore a BOUNDED memory (``INTEREST_EVIDENCE_CAP``, ADR-407): when it is full, older
evidence makes room for a fresh sign in proportion, the contrary side rounded up so
that a streak of thumbs-up really erases old thumbs-down (plain rounding leaves them
stuck: 16 and 4 stayed 16 and 4 for ever). The score then follows the share of recent
reactions that were positive, in whole numbers, with no randomness — a preview and the
write it announces compute the same thing.
"""

from typing import get_args

from src.core.config import settings
from src.core.constants import INTEREST_FEEDBACK_SIGNAL_WEIGHT
from src.domains.interests.models import InterestStatus
from src.domains.interests.schemas import InterestFeedbackKind


def bounded_evidence(positive: int, negative: int, *, cap: int) -> tuple[int, int]:
    """Bring two counts back under the cap, keeping their balance.

    For counts that were not built one sign at a time: two interests merged, a row
    written before the cap, a value typed by hand.

    Args:
        positive: Positive evidence.
        negative: Negative evidence.
        cap: The most evidence a row keeps (positive).

    Returns:
        The two counts, summing to at most ``cap``.
    """
    total = positive + negative
    if total <= cap:
        return positive, negative
    kept_positive = min(cap, (2 * positive * cap + total) // (2 * total))  # half up
    return kept_positive, cap - kept_positive


def with_evidence(
    positive: int, negative: int, *, likes: int = 0, dislikes: int = 0, cap: int
) -> tuple[int, int]:
    """The two counts after a fresh sign, older evidence making room under the cap.

    Args:
        positive: Positive evidence so far.
        negative: Negative evidence so far.
        likes: Fresh positive evidence.
        dislikes: Fresh negative evidence.
        cap: The most evidence a row keeps (positive).

    Returns:
        The two counts, the fresh sign included.
    """
    excess = positive + negative + likes + dislikes - cap
    if excess > 0:
        positive, negative = _make_room(
            positive, negative, excess, fresh_is_positive=likes >= dislikes
        )
    return positive + likes, negative + dislikes


def _make_room(
    positive: int, negative: int, excess: int, *, fresh_is_positive: bool
) -> tuple[int, int]:
    """Remove ``excess`` units of old evidence in proportion, the contrary side rounded up."""
    total = positive + negative
    if total <= excess:
        return 0, 0
    contrary, own = (negative, positive) if fresh_is_positive else (positive, negative)
    from_contrary = min(contrary, -(-excess * contrary // total))  # ceiling of its share
    from_own = min(own, excess - from_contrary)
    contrary -= from_contrary + (excess - from_contrary - from_own)
    own -= from_own
    return (own, contrary) if fresh_is_positive else (contrary, own)


def feedback_signal_changes(
    positive: int, negative: int, status: str, feedback: InterestFeedbackKind
) -> tuple[int, int, str]:
    """The counts and the status after a person's verdict on a notification.

    Args:
        positive: Positive evidence so far.
        negative: Negative evidence so far.
        status: The interest's status.
        feedback: The verdict.

    Returns:
        (positive, negative, status) once the verdict is applied.

    Raises:
        ValueError: On a verdict this policy does not know.
    """
    cap = settings.interest_evidence_cap
    if feedback == "thumbs_up":
        kept = with_evidence(positive, negative, likes=INTEREST_FEEDBACK_SIGNAL_WEIGHT, cap=cap)
        return kept[0], kept[1], status
    if feedback == "thumbs_down":
        kept = with_evidence(positive, negative, dislikes=INTEREST_FEEDBACK_SIGNAL_WEIGHT, cap=cap)
        return kept[0], kept[1], status
    if feedback == "block":
        return positive, negative, InterestStatus.BLOCKED.value
    raise ValueError("Select a source feedback verdict")


if set(get_args(InterestFeedbackKind)) != {"thumbs_up", "thumbs_down", "block"}:
    raise AssertionError("New source feedback verdicts require a reviewed effect policy")

"""
Repository for the interests a person holds.

Provides optimized queries for:
- Interest CRUD operations
- Weight calculations
- Signal updates and status transitions
- Deduplication checks

The notifications told about them have their own repository
(``notification_repository.py``).
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from src.core.config import settings
from src.core.constants import (
    INTEREST_ACTIVE_LIST_LIMIT,
    INTEREST_DECAY_FLOOR,
    INTEREST_INITIAL_NEGATIVE_SIGNALS,
    INTEREST_INITIAL_POSITIVE_SIGNALS,
    INTEREST_MENTION_SIGNAL_WEIGHT,
    INTEREST_USER_LIST_LIMIT,
)
from src.domains.interests.feedback_policy import (
    bounded_evidence,
    feedback_signal_changes,
    with_evidence,
)
from src.domains.interests.models import (
    InterestNotification,
    InterestStatus,
    UserInterest,
)
from src.domains.interests.schemas import InterestFeedbackKind
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


def _later(first: datetime | None, second: datetime | None) -> datetime | None:
    """The later of two optional instants; None only when both are."""
    if first is None or second is None:
        return first or second
    return max(first, second)


class InterestRepository:
    """
    Repository for UserInterest database operations.

    Provides CRUD operations and specialized queries for:
    - Interest retrieval with computed weights
    - Deduplication via embedding similarity
    - Status transitions and updates
    """

    def __init__(self, db: AsyncSession):
        """Initialize repository with database session."""
        self.db = db

    # =========================================================================
    # CRUD Operations
    # =========================================================================

    async def create(
        self,
        user_id: UUID,
        topic: str,
        category: str,
        embedding: list[float] | None = None,
        *,
        interest_id: UUID | None = None,
    ) -> UserInterest:
        """
        Create a new interest for a user.

        Args:
            user_id: User UUID
            topic: Interest topic
            category: Interest category
            embedding: Optional embedding for deduplication

        Returns:
            Created UserInterest instance
        """
        interest = UserInterest(
            id=interest_id,
            user_id=user_id,
            topic=topic,
            category=category,
            positive_signals=INTEREST_INITIAL_POSITIVE_SIGNALS,
            negative_signals=INTEREST_INITIAL_NEGATIVE_SIGNALS,
            status=InterestStatus.ACTIVE.value,
            last_mentioned_at=datetime.now(UTC),
            embedding=embedding,
        )
        self.db.add(interest)
        await self.db.flush()

        logger.info(
            "interest_created",
            user_id=str(user_id),
            interest_id=str(interest.id),
            category=category,
        )

        return interest

    async def get_by_id(self, interest_id: UUID, *, lock: bool = False) -> UserInterest | None:
        """Get interest by ID."""
        query = (
            select(UserInterest)
            .where(UserInterest.id == interest_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update()
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def get_by_user_and_topic(self, user_id: UUID, topic: str) -> UserInterest | None:
        """Get interest by user and exact topic match."""
        result = await self.db.execute(
            select(UserInterest).where(
                and_(
                    UserInterest.user_id == user_id,
                    UserInterest.topic == topic,
                )
            )
        )
        return result.scalar_one_or_none()

    async def get_by_user_and_topic_ci(self, user_id: UUID, topic: str) -> UserInterest | None:
        """Get interest by user and case-insensitive exact topic match.

        Closes the dedup hole where an embedding failure at creation time let
        pure case variants slip past ("Anthropic" vs "anthropic", ADR-131).

        Args:
            user_id: User UUID.
            topic: Topic to match, case-insensitively.

        Returns:
            The matching UserInterest, or None.
        """
        result = await self.db.execute(
            select(UserInterest).where(
                and_(
                    UserInterest.user_id == user_id,
                    func.lower(UserInterest.topic) == topic.lower(),
                )
            )
        )
        return result.scalars().first()

    async def get_by_user_topic_category(
        self, user_id: UUID, topic: str, category: str
    ) -> UserInterest | None:
        """
        Get interest by user, topic, and category.

        Used for uniqueness check when updating interests.
        Same topic can exist in different categories.

        Args:
            user_id: User UUID
            topic: Interest topic
            category: Interest category

        Returns:
            UserInterest if found, None otherwise
        """
        result = await self.db.execute(
            select(UserInterest).where(
                and_(
                    UserInterest.user_id == user_id,
                    UserInterest.topic == topic,
                    UserInterest.category == category,
                )
            )
        )
        return result.scalar_one_or_none()

    async def update(
        self,
        interest: UserInterest,
        topic: str | None = None,
        category: str | None = None,
        positive_signals: int | None = None,
        negative_signals: int | None = None,
        embedding: list[float] | None = None,
    ) -> UserInterest:
        """
        Update an existing interest.

        Only updates fields that are not None.
        Embedding should be regenerated by caller if topic changes.
        A topic change also resets the derived subject label to NULL so the
        clustering job relabels it (ADR-131), mirroring the extraction path.

        Args:
            interest: UserInterest to update
            topic: New topic (triggers embedding regeneration)
            category: New category
            positive_signals: New positive signals count
            negative_signals: New negative signals count
            embedding: New embedding (if topic changed)

        Returns:
            Updated UserInterest instance
        """
        if topic is not None and topic != interest.topic:
            interest.topic = topic
            interest.subject = None
        if category is not None:
            interest.category = category
        if positive_signals is not None:
            interest.positive_signals = positive_signals
        if negative_signals is not None:
            interest.negative_signals = negative_signals
        # Counts typed by hand answer to the same bounded memory as every other
        # sign: left above it, the next thumbs-up would be seen to lower the score.
        interest.positive_signals, interest.negative_signals = bounded_evidence(
            interest.positive_signals,
            interest.negative_signals,
            cap=settings.interest_evidence_cap,
        )
        if embedding is not None:
            interest.embedding = embedding

        await self.db.flush()

        logger.info(
            "interest_updated",
            interest_id=str(interest.id),
            user_id=str(interest.user_id),
        )

        return interest

    async def get_all_for_user(
        self,
        user_id: UUID,
        status: str | None = None,
        limit: int = INTEREST_USER_LIST_LIMIT,
    ) -> list[UserInterest]:
        """
        Get all interests for a user.

        Args:
            user_id: User UUID
            status: Optional filter by status
            limit: Maximum results

        Returns:
            List of UserInterest, most recent first. Effective weights are
            computed in Python by callers (calculate_effective_weight);
            SQL cannot order by them.
        """
        query = select(UserInterest).where(UserInterest.user_id == user_id)

        if status:
            query = query.where(UserInterest.status == status)

        query = (
            query.order_by(UserInterest.created_at.desc())
            .limit(limit)
            .execution_options(populate_existing=True)
        )
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_active_for_user(
        self,
        user_id: UUID,
        limit: int = INTEREST_ACTIVE_LIST_LIMIT,
    ) -> list[UserInterest]:
        """Get active interests for a user."""
        return await self.get_all_for_user(
            user_id=user_id,
            status=InterestStatus.ACTIVE.value,
            limit=limit,
        )

    async def count_active_for_user(self, user_id: UUID) -> int:
        """EXACT number of active interests (ADR-185) — the total beside a page."""
        stmt = select(func.count(UserInterest.id)).where(
            UserInterest.user_id == user_id,
            UserInterest.status == InterestStatus.ACTIVE.value,
        )
        return int((await self.db.execute(stmt)).scalar_one())

    async def list_active_by_signals(self, user_id: UUID, *, limit: int) -> list[UserInterest]:
        """Active interests, strongest first over the WHOLE set, one bounded page.

        The balance of signals is arithmetic SQL can order by; the effective
        (decayed) weight is not — for a portrait, which reads posture and not a
        ranking to notify from, the balance is the honest order.

        Args:
            user_id: Owner.
            limit: Page bound.

        Returns:
            The interests, strongest first, most recently mentioned first among equals.
        """
        balance = UserInterest.positive_signals - UserInterest.negative_signals
        stmt = (
            select(UserInterest)
            .where(
                UserInterest.user_id == user_id,
                UserInterest.status == InterestStatus.ACTIVE.value,
            )
            .order_by(balance.desc(), UserInterest.last_mentioned_at.desc(), UserInterest.id.desc())
            .limit(limit)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_for_dedup(
        self,
        user_id: UUID,
        limit: int,
    ) -> list[UserInterest]:
        """Get the interests deduplication must compare a new topic against.

        Every status, deliberately — NOT ``get_active_for_user``. A BLOCKED row
        that dedup cannot see is a subject the user rejected and the extractor
        re-creates under a neighbouring label (observed in production 25 minutes
        after the block, 2026-07-27); a DORMANT row that dedup cannot see is
        duplicated instead of being revived by ``consolidate_on_mention``.

        Args:
            user_id: Owner of the interests.
            limit: Scan window — ``settings.interest_dedup_scan_limit``, larger
                than the prompt window on purpose (rows are ordered newest
                first, so a short window drops the oldest, strongest ones).

        Returns:
            Interests of every status, most recent first.
        """
        return await self.get_all_for_user(user_id=user_id, status=None, limit=limit)

    async def delete(self, interest: UserInterest) -> None:
        """Delete an interest."""
        await self.db.delete(interest)

        logger.info(
            "interest_deleted",
            interest_id=str(interest.id),
            user_id=str(interest.user_id),
        )

    # =========================================================================
    # Weight Calculations
    # =========================================================================

    def calculate_weight(self, interest: UserInterest) -> float:
        """
        Calculate Bayesian confidence weight.

        Uses Beta distribution with configurable prior (default 2, 1) for optimistic start.
        Prior values are configurable via INTEREST_PRIOR_ALPHA and INTEREST_PRIOR_BETA
        environment variables.

        Args:
            interest: UserInterest instance

        Returns:
            Weight between 0.0 and 1.0
        """
        alpha = settings.interest_prior_alpha + interest.positive_signals
        beta = settings.interest_prior_beta + interest.negative_signals
        return alpha / (alpha + beta)

    def calculate_effective_weight(
        self,
        interest: UserInterest,
        decay_rate_per_day: float | None = None,
        now: datetime | None = None,
    ) -> float:
        """
        Calculate effective weight with temporal decay.

        The rate defaults to ``INTEREST_DECAY_RATE_PER_DAY``, never to a
        literal. It used to default to 0.01 while the setting was 0.005, and
        the one caller that omitted the argument — the notification RANKING —
        therefore applied a decay twice as fast as the one the API displayed:
        0.083 against 0.458 for an interest last mentioned 90 days ago. Every
        call site passes the setting today, so this fallback is unreachable in
        production; it exists so that omitting the argument can never again
        mean "some other rate".

        Args:
            interest: UserInterest instance
            decay_rate_per_day: Decay rate per day. None reads the setting.
            now: Current datetime (defaults to UTC now)

        Returns:
            Effective weight with decay applied
        """
        now = now or datetime.now(UTC)
        if decay_rate_per_day is None:
            decay_rate_per_day = settings.interest_decay_rate_per_day
        base_weight = self.calculate_weight(interest)

        days_since = self.days_without_a_sign(interest, now)
        decay = max(INTEREST_DECAY_FLOOR, 1.0 - (days_since * decay_rate_per_day))

        return base_weight * decay

    @staticmethod
    def days_without_a_sign(interest: UserInterest, now: datetime) -> int:
        """Whole days since the last sign of interest — a mention, or a liked notification.

        The ONE reading the decay applies and the explanation shows. Never
        negative: a sign stamped a moment after ``now`` (two clocks, one request)
        used to read « minus one day » and lift the score above its own base.

        Args:
            interest: UserInterest instance.
            now: The instant the score is read at.

        Returns:
            The number of whole days, zero or more.
        """
        return max(0, (now - interest.last_signal_at).days)

    async def get_top_weighted_interests(
        self,
        user_id: UUID,
        top_percent: float = 0.2,
        min_count: int = 1,
        exclude_in_cooldown: bool = True,
        cooldown_hours: int = 24,
        now: datetime | None = None,
        decay_rate_per_day: float | None = None,
    ) -> list[tuple[UserInterest, float]]:
        """
        Get top N% weighted interests — the LEGACY uniform draw's candidates.

        The calibrated draw (``INTEREST_SELECTION_MODE=subject_rarity``, the
        default) reads :meth:`get_scored_active_interests` instead.

        The decay rate defaults to the SETTING, not to
        ``calculate_effective_weight``'s signature default. This path was the
        only one of four taking the hardcoded 0.01 while the API, the extraction
        and the cleanup job all read ``INTEREST_DECAY_RATE_PER_DAY`` (0.005 in
        `.env` and `.env.example`). The reader was therefore shown a weight the
        ranking did not use — 0.458 displayed against 0.083 applied at 90 days
        without a mention — and ``top_percent`` cut a distribution nobody could see.

        Resolved in the BODY rather than as a default expression: a default is
        evaluated at import time and would freeze whatever the settings held
        then, which no test could change and no reload could refresh.

        Args:
            user_id: User UUID
            top_percent: Top percentage to select (default 20%)
            min_count: Minimum interests to return
            exclude_in_cooldown: Exclude recently notified
            cooldown_hours: Cooldown period in hours
            now: Current datetime
            decay_rate_per_day: Override the configured decay. Left to callers
                that own a different horizon (none today) — the default is the
                setting, so display and selection cannot drift again.

        Returns:
            List of (interest, effective_weight) tuples sorted by weight
        """
        now = now or datetime.now(UTC)
        cooldown_threshold = now - timedelta(hours=cooldown_hours)
        weighted = [
            (interest, weight)
            for interest, weight in self._scored(
                await self.get_active_for_user(user_id), now, decay_rate_per_day
            )
            if not (
                exclude_in_cooldown
                and interest.last_notified_at
                and interest.last_notified_at > cooldown_threshold
            )
        ]

        # Sort by weight descending
        weighted.sort(key=lambda x: x[1], reverse=True)

        # Select top N%
        count = max(min_count, int(len(weighted) * top_percent))
        return weighted[:count]

    async def get_scored_active_interests(
        self,
        user_id: UUID,
        now: datetime | None = None,
        decay_rate_per_day: float | None = None,
    ) -> list[tuple[UserInterest, float]]:
        """EVERY active interest of a person with the score their settings show.

        What the calibrated draw weighs (ADR-407): the figure the person reads
        beside each interest. Every one of them, never a page: an interest left
        out of this read weighs nothing in its subject and is never told —
        ``get_active_for_user`` keeps the newest fifty. The embedding stays in the
        database: the draw reads no vector.

        Args:
            user_id: User UUID.
            now: Current datetime (defaults to UTC now).
            decay_rate_per_day: Override the configured decay; the setting by default.

        Returns:
            (interest, effective weight) pairs, oldest interest first.
        """
        result = await self.db.execute(
            select(UserInterest)
            .where(
                UserInterest.user_id == user_id,
                UserInterest.status == InterestStatus.ACTIVE.value,
            )
            .options(defer(UserInterest.embedding))
            .order_by(UserInterest.created_at, UserInterest.id)
        )
        return self._scored(
            list(result.scalars().all()), now or datetime.now(UTC), decay_rate_per_day
        )

    def _scored(
        self,
        interests: list[UserInterest],
        now: datetime,
        decay_rate_per_day: float | None,
    ) -> list[tuple[UserInterest, float]]:
        """Attach its effective weight to each interest (the setting's decay by default)."""
        if decay_rate_per_day is None:
            decay_rate_per_day = settings.interest_decay_rate_per_day
        return [
            (
                interest,
                self.calculate_effective_weight(
                    interest, decay_rate_per_day=decay_rate_per_day, now=now
                ),
            )
            for interest in interests
        ]

    # =========================================================================
    # Signal Updates
    # =========================================================================

    async def consolidate_on_mention(
        self,
        interest: UserInterest,
        now: datetime | None = None,
    ) -> None:
        """
        Consolidate interest on user mention.

        Counts the mention as one positive sign, under the bounded memory, and
        updates last_mentioned_at.
        """
        now = now or datetime.now(UTC)
        interest.positive_signals, interest.negative_signals = with_evidence(
            interest.positive_signals,
            interest.negative_signals,
            likes=INTEREST_MENTION_SIGNAL_WEIGHT,
            cap=settings.interest_evidence_cap,
        )
        interest.last_mentioned_at = now

        # Reset dormant status if was dormant
        if interest.status == InterestStatus.DORMANT.value:
            interest.status = InterestStatus.ACTIVE.value
            interest.dormant_since = None

        logger.debug(
            "interest_consolidated",
            interest_id=str(interest.id),
            positive_signals=interest.positive_signals,
        )

    async def apply_feedback(
        self,
        interest: UserInterest,
        feedback: InterestFeedbackKind,
    ) -> None:
        """
        Apply user feedback to interest.

        A thumbs-up is a sign of interest: it stamps ``last_thumbs_up_at``, which
        the score's decay and the dormancy read beside the last mention (ADR-407).
        A thumbs-down lowers the score and refreshes nothing.

        Args:
            interest: UserInterest instance
            feedback: "thumbs_up", "thumbs_down", or "block"
        """
        interest.positive_signals, interest.negative_signals, interest.status = (
            feedback_signal_changes(
                interest.positive_signals, interest.negative_signals, interest.status, feedback
            )
        )
        if feedback == "thumbs_up":
            interest.last_thumbs_up_at = datetime.now(UTC)

        logger.info(
            "interest_feedback_applied",
            interest_id=str(interest.id),
            feedback=feedback,
            new_status=interest.status,
        )

    async def mark_notified(
        self,
        interest: UserInterest,
        now: datetime | None = None,
    ) -> None:
        """Mark interest as notified (update cooldown)."""
        now = now or datetime.now(UTC)
        interest.last_notified_at = now

    async def mark_searched(self, interest: UserInterest, now: datetime | None = None) -> None:
        """An interest was searched and holds nothing to tell: it rests (ADR-407).

        Args:
            interest: UserInterest instance.
            now: The instant of the search (defaults to UTC now).
        """
        interest.last_searched_at = now or datetime.now(UTC)
        await self.db.flush()

    async def mark_dormant(
        self,
        interest: UserInterest,
        now: datetime | None = None,
    ) -> None:
        """Mark interest as dormant."""
        now = now or datetime.now(UTC)
        interest.status = InterestStatus.DORMANT.value
        interest.dormant_since = now

        logger.info(
            "interest_marked_dormant",
            interest_id=str(interest.id),
            user_id=str(interest.user_id),
        )

    async def reactivate(
        self,
        interest: UserInterest,
        now: datetime | None = None,
    ) -> UserInterest:
        """Reactivate a dormant interest by resetting it to a fresh state.

        Mirrors the initial state set by ``create()``: signal counters reset,
        status returns to ACTIVE, and ``last_mentioned_at`` is refreshed so the
        nightly cleanup will not immediately re-dormant it (a fresh interest's
        effective weight is ~0.75, above the 0.5 dormancy threshold). The topic,
        category, and embedding are preserved.

        Args:
            interest: UserInterest to reactivate.
            now: Current datetime (defaults to UTC now).

        Returns:
            The reactivated UserInterest.
        """
        now = now or datetime.now(UTC)
        interest.positive_signals = INTEREST_INITIAL_POSITIVE_SIGNALS
        interest.negative_signals = INTEREST_INITIAL_NEGATIVE_SIGNALS
        interest.status = InterestStatus.ACTIVE.value
        interest.last_mentioned_at = now
        interest.last_notified_at = None
        interest.dormant_since = None

        await self.db.flush()

        logger.info(
            "interest_reactivated",
            interest_id=str(interest.id),
            user_id=str(interest.user_id),
        )
        return interest

    # =========================================================================
    # Bulk Operations
    # =========================================================================

    async def merge_interests(self, keep: UserInterest, dup: UserInterest) -> UserInterest:
        """Merge a duplicate interest into a kept one (ADR-131 retro-merge).

        Signals are summed then brought back under the bounded memory in
        proportion, activity timestamps take the max, notifications are repointed
        to preserve the audit trail and rarity counts, and the kept interest's
        subject resets to NULL so the clustering job relabels it.
        BLOCKED status on either side wins (user intent is preserved).

        Args:
            keep: The interest that survives.
            dup: The interest merged away (deleted).

        Returns:
            The kept, updated UserInterest.
        """
        keep.positive_signals, keep.negative_signals = bounded_evidence(
            keep.positive_signals + dup.positive_signals,
            keep.negative_signals + dup.negative_signals,
            cap=settings.interest_evidence_cap,
        )
        keep.last_mentioned_at = max(keep.last_mentioned_at, dup.last_mentioned_at)
        keep.last_thumbs_up_at = _later(keep.last_thumbs_up_at, dup.last_thumbs_up_at)
        keep.last_notified_at = _later(keep.last_notified_at, dup.last_notified_at)
        if dup.status == InterestStatus.BLOCKED.value:
            keep.status = InterestStatus.BLOCKED.value
        keep.subject = None

        await self.db.execute(
            update(InterestNotification)
            .where(InterestNotification.interest_id == dup.id)
            .values(interest_id=keep.id)
        )
        await self.db.delete(dup)
        await self.db.flush()

        logger.info(
            "interests_merged",
            kept_id=str(keep.id),
            duplicate_id=str(dup.id),
            positive_signals=keep.positive_signals,
        )
        return keep

    async def delete_all_for_user(self, user_id: UUID) -> int:
        """
        Delete all interests for a user (GDPR erasure).

        Args:
            user_id: User UUID

        Returns:
            Number of deleted interests
        """
        result = await self.db.execute(delete(UserInterest).where(UserInterest.user_id == user_id))

        deleted: int = result.rowcount  # type: ignore[attr-defined]
        if deleted > 0:
            logger.info(
                "interests_delete_all_for_user",
                user_id=str(user_id),
                count=deleted,
            )

        return deleted

    async def delete_dormant_older_than(
        self,
        days: int,
        now: datetime | None = None,
    ) -> int:
        """
        Delete interests dormant for more than N days.

        Args:
            days: Days threshold for deletion
            now: Current datetime

        Returns:
            Number of deleted interests
        """
        now = now or datetime.now(UTC)
        threshold = now - timedelta(days=days)

        result = await self.db.execute(
            delete(UserInterest).where(
                and_(
                    UserInterest.status == InterestStatus.DORMANT.value,
                    UserInterest.dormant_since <= threshold,
                )
            )
        )

        deleted: int = result.rowcount  # type: ignore[attr-defined]
        if deleted > 0:
            logger.info(
                "dormant_interests_deleted",
                count=deleted,
                threshold_days=days,
            )

        return deleted

    async def get_interests_for_embedding_update(
        self,
        limit: int = INTEREST_USER_LIST_LIMIT,
    ) -> list[UserInterest]:
        """Get interests without embeddings for batch embedding update."""
        result = await self.db.execute(
            select(UserInterest).where(UserInterest.embedding.is_(None)).limit(limit)
        )
        return list(result.scalars().all())

    async def count_by_user_ids(self, user_ids: list[UUID]) -> dict[UUID, int]:
        """
        Count interests per user for multiple users (batch operation).

        Args:
            user_ids: List of user UUIDs

        Returns:
            Dict mapping user_id to interest count
        """
        if not user_ids:
            return {}

        result = await self.db.execute(
            select(UserInterest.user_id, func.count(UserInterest.id))
            .where(UserInterest.user_id.in_(user_ids))
            .group_by(UserInterest.user_id)
        )

        counts = {row[0]: row[1] for row in result.all()}

        # Fill in zeros for users with no interests
        for user_id in user_ids:
            if user_id not in counts:
                counts[user_id] = 0

        return counts

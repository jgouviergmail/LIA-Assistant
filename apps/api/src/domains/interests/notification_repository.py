"""Repository for the notifications the interests told a person.

One row per telling, the ledger the proactive draw, the heartbeat and the history read:
the lookback the rests and the rarity counts are computed from, the stories already
told, the writer's own recent words, and the verdict the person gave on a notification.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.domains.interests.history_queries import (
    interest_history_count_statement,
    interest_history_rows,
)
from src.domains.interests.models import InterestNotification, UserInterest
from src.infrastructure.database.day_tally import DayTally, DayWindow, read_day_tally
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class InterestNotificationRepository:
    """
    Repository for InterestNotification database operations.

    Provides queries for:
    - Notification tracking
    - Quota checking
    - Deduplication
    """

    def __init__(self, db: AsyncSession):
        """Initialize repository with database session."""
        self.db = db

    async def count_history_for_user(self, user_id: UUID) -> int:
        """Exact number of notifications this account's history holds.

        The ONE implementation of "how many are there": ``get_history``
        delegates its own total here rather than repeating the filter, so the
        hub badge and the page it describes cannot drift apart (ADR-185). It
        also lets the badge be answered without paying for a page of rows.

        Args:
            user_id: Owner.

        Returns:
            Exact count.
        """
        result = await self.db.execute(interest_history_count_statement(user_id))
        return int(result.scalar() or 0)

    async def tally_history_for_user(self, user_id: UUID, day: DayWindow) -> DayTally:
        """The history's exact total and how many were sent on the person's ``day``.

        Args:
            user_id: Owner.
            day: The person's local day, as instants.

        Returns:
            Both figures, from one statement over the history's own rows.
        """
        return await read_day_tally(
            self.db, interest_history_rows(user_id), InterestNotification.created_at, day
        )

    async def get_history(
        self,
        user_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[InterestNotification], int]:
        """One page of this user's interest notifications, newest first.

        Mirrors ``HeartbeatNotificationRepository.get_history`` deliberately:
        the two histories share a panel and a card, so a divergence in ordering
        or in what "total" means would be visible side by side.

        The total is an EXACT aggregate over the whole set, never the length of
        the page (ADR-185): a figure shown to the reader is a claim, and
        "10 of 10" on an account with 200 notifications is a false one.

        Args:
            user_id: Owner — scopes both reads.
            limit: Page size.
            offset: Page offset.

        Returns:
            Tuple of (notifications, exact total).
        """
        # The total comes from `count_history_for_user`, never from a second
        # copy of the filter: the hub badge and this page describe one set, and
        # two filters for one figure is how they start disagreeing (ADR-185).
        total = await self.count_history_for_user(user_id)

        result = await self.db.execute(
            select(InterestNotification)
            # Eager, not lazy: the caller reads `notification.interest.topic`,
            # and under asyncio touching a lazy relationship after the query
            # returned raises `MissingGreenlet` — a 500 on a page that looks
            # perfectly fine in a mocked test.
            .options(
                selectinload(
                    InterestNotification.interest.and_(UserInterest.user_id == user_id)
                ).load_only(UserInterest.topic),
            )
            .where(InterestNotification.user_id == user_id)
            .order_by(InterestNotification.created_at.desc(), InterestNotification.id.desc())
            .limit(limit)
            .offset(offset)
            .execution_options(populate_existing=True)
        )
        return list(result.scalars().all()), total

    async def create(
        self,
        user_id: UUID,
        interest_id: UUID | None,
        run_id: str,
        content_hash: str,
        source: str,
        content: str | None = None,
        story_keys: Sequence[str] = (),
    ) -> InterestNotification:
        """
        Create a notification record.

        Args:
            user_id: User UUID
            interest_id: Interest UUID (nullable)
            run_id: Unique run ID for token tracking
            content_hash: SHA256 hash of content
            source: Content source
            content: The message the user received. Optional: a row without it
                renders without its paragraph rather than with an invented one.
            story_keys: Digests of the stories the notification told
                (``stories.story_keys``), which no later search tells again.

        Returns:
            Created InterestNotification instance
        """
        notification = InterestNotification(
            user_id=user_id,
            interest_id=interest_id,
            run_id=run_id,
            content=content,
            content_hash=content_hash,
            source=source,
            story_keys=list(story_keys),
        )
        self.db.add(notification)
        await self.db.flush()

        logger.info(
            "interest_notification_created",
            user_id=str(user_id),
            notification_id=str(notification.id),
            source=source,
            run_id=run_id,
        )

        return notification

    async def get_by_id(self, notification_id: UUID) -> InterestNotification | None:
        """Get notification by ID."""
        result = await self.db.execute(
            select(InterestNotification).where(InterestNotification.id == notification_id)
        )
        return result.scalar_one_or_none()

    async def get_recent_servings(
        self,
        user_id: UUID,
        days: int,
        now: datetime | None = None,
    ) -> list[tuple[UUID | None, datetime]]:
        """Which interest a person was told about, and when, within a lookback window.

        Feeds the rests and the rarity counts of the draw (ADR-131) and the varied
        sample of the heartbeat (ADR-135). Two columns, never the rows: a row carries
        the message and the keys of its stories, and the draw reads neither.
        Uses ix_interest_notifications_user_created.

        Args:
            user_id: User UUID.
            days: Lookback window in days.
            now: Current datetime (defaults to UTC now).

        Returns:
            (interest_id, created_at) pairs, most recent first; the id is None for
            an interest deleted since.
        """
        now = now or datetime.now(UTC)
        threshold = now - timedelta(days=days)
        result = await self.db.execute(
            select(InterestNotification.interest_id, InterestNotification.created_at)
            .where(
                and_(
                    InterestNotification.user_id == user_id,
                    InterestNotification.created_at >= threshold,
                )
            )
            .order_by(InterestNotification.created_at.desc())
        )
        return [(interest_id, created_at) for interest_id, created_at in result.all()]

    async def get_told_story_keys(self, user_id: UUID, *, since: datetime) -> frozenset[str]:
        """The keys of every story the person was told since an instant (ADR-407).

        Across all their interests: an article told under one is not told again
        under another. Uses ix_interest_notifications_user_created.

        Args:
            user_id: User UUID.
            since: The oldest telling that counts (aware).

        Returns:
            The keys, as ``stories.story_keys`` wrote them.
        """
        result = await self.db.execute(
            select(InterestNotification.story_keys).where(
                InterestNotification.user_id == user_id,
                InterestNotification.created_at >= since,
                func.cardinality(InterestNotification.story_keys) > 0,
            )
        )
        return frozenset(key for keys in result.scalars() for key in keys)

    async def get_recent_tellings(
        self, interest_id: UUID, *, limit: int
    ) -> tuple[tuple[datetime, str], ...]:
        """The last messages a person received about one interest, newest first.

        What the writer is shown of its own words, so that it neither repeats itself
        nor opens the same way twice. Uses ix_interest_notifications_interest_created.

        Args:
            interest_id: Interest UUID.
            limit: The most messages returned.

        Returns:
            (sent at, message) pairs; a row that kept no message is left out.
        """
        result = await self.db.execute(
            select(InterestNotification.created_at, InterestNotification.content)
            .where(
                InterestNotification.interest_id == interest_id,
                InterestNotification.content.is_not(None),
            )
            .order_by(InterestNotification.created_at.desc(), InterestNotification.id.desc())
            .limit(limit)
        )
        return tuple((sent_at, content) for sent_at, content in result.all())

    async def get_recent_messages(
        self, user_id: UUID, *, since: datetime, limit: int
    ) -> tuple[str, ...]:
        """The last messages a person received, whatever the interest, newest first.

        What an observation holds a new story against: the writer is shown the last
        messages of ONE interest, and the same event may have been told for another.
        Uses ix_interest_notifications_user_created.

        Args:
            user_id: User UUID.
            since: The oldest instant read (aware).
            limit: The most messages returned.

        Returns:
            The messages as they were sent; a row that kept none is left out.
        """
        result = await self.db.execute(
            select(InterestNotification.content)
            .where(
                InterestNotification.user_id == user_id,
                InterestNotification.created_at >= since,
                InterestNotification.content.is_not(None),
            )
            .order_by(InterestNotification.created_at.desc(), InterestNotification.id.desc())
            .limit(limit)
        )
        return tuple(content for content in result.scalars() if content)

    async def update_feedback_by_run_id(
        self,
        run_id: str,
        user_id: UUID,
        interest_id: UUID,
        feedback: str,
    ) -> bool:
        """Record the user's verdict on the notification identified by ``run_id``.

        Replaces an unused ``update_feedback(notification_id, feedback)`` that
        had no caller and no ownership filter: the audit column stayed NULL on
        every one of the 989 production rows, so anyone reading that table —
        including a dashboard — concluded the user never gave feedback, while
        the interest itself was correctly updated by ``apply_feedback``.

        ``run_id`` is the join the archived chat card already carries in its
        metadata (verified in production: 166/166 archived cards have one), so
        the verdict lands on the exact notification the user was looking at
        rather than on a guessed "most recent" row.

        Args:
            run_id: Unique run identifier of the notification.
            user_id: Owner — scopes the write, so a forged run_id from another
                tenant updates nothing.
            interest_id: Selected interest — prevents attributing a verdict to
                another notification belonging to the same account.
            feedback: One of ``thumbs_up``, ``thumbs_down``, ``block``.

        Returns:
            True when a row was updated.
        """
        result = await self.db.execute(
            update(InterestNotification)
            .where(
                and_(
                    InterestNotification.run_id == run_id,
                    InterestNotification.user_id == user_id,
                    InterestNotification.interest_id == interest_id,
                )
            )
            .values(user_feedback=feedback, feedback_at=datetime.now(UTC))
        )
        return result.rowcount > 0  # type: ignore[attr-defined, no-any-return]

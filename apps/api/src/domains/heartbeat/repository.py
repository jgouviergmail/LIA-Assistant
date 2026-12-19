"""
Heartbeat Autonome domain repository.

Provides database operations for HeartbeatNotification audit records:
- CRUD operations
- History queries with pagination
- Feedback updates
- Content hash deduplication
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import Select, and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only, raiseload

from src.domains.heartbeat.models import HeartbeatNotification, HeartbeatTrigger
from src.domains.shared.display_queries import display_name_key, read_display_page
from src.domains.shared.display_query import DisplayQuery
from src.infrastructure.database.day_tally import DayTally, DayWindow, read_day_tally

logger = structlog.get_logger(__name__)


def _history_rows(user_id: UUID) -> Select[tuple[UUID]]:
    """The history's rows: the ONE filter its count, its tally and its badge share."""
    return select(HeartbeatNotification.id).where(HeartbeatNotification.user_id == user_id)


class HeartbeatNotificationRepository:
    """Repository for HeartbeatNotification database operations.

    Provides queries for:
    - Notification creation and retrieval
    - Quota checking (daily count per user)
    - Paginated history
    - Content hash deduplication
    - User feedback
    """

    def __init__(self, db: AsyncSession) -> None:
        """Initialize repository with database session."""
        self.db = db

    async def create(
        self,
        user_id: UUID,
        run_id: str,
        content: str,
        content_hash: str,
        sources_used: str,
        decision_reason: str | None = None,
        priority: str = "low",
        tokens_in: int = 0,
        tokens_out: int = 0,
        model_name: str | None = None,
        notification_id: UUID | None = None,
        trigger: HeartbeatTrigger = "tick",
    ) -> HeartbeatNotification:
        """Create an audit record for a sent heartbeat notification.

        Args:
            user_id: User UUID.
            run_id: Unique run ID for token tracking.
            content: The notification message sent.
            content_hash: SHA256 hash for deduplication.
            sources_used: JSON string of source types.
            decision_reason: LLM's reason for deciding to notify.
            priority: Notification priority (low, medium, high).
            tokens_in: Total input tokens consumed.
            tokens_out: Total output tokens consumed.
            model_name: LLM model used.
            notification_id: Primary key to create the row UNDER. The caller
                pre-generates it so the identifier the archived chat card
                carries (``metadata.target_id``) and this row's ``id`` are the
                same value — the feedback route resolves the card by that id.
                ``None`` falls back to the model default, which is only safe
                when no card will ever point at the row.
            trigger: What woke the decision — ``tick``, ``push`` (ADR-261) or
                ``moment`` (ADR-281). The history reads it to say a
                notification answered an event rather than a clock.

        Returns:
            Created HeartbeatNotification instance.
        """
        # `id=None` is safe: the model's `default=uuid.uuid4` still fires for
        # an explicitly-None primary key (verified against SQLAlchemy 2.x), so
        # the optional argument needs no conditional splat.
        notification = HeartbeatNotification(
            id=notification_id,
            user_id=user_id,
            run_id=run_id,
            content=content,
            content_hash=content_hash,
            sources_used=sources_used,
            decision_reason=decision_reason,
            priority=priority,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            model_name=model_name,
            trigger=trigger,
        )
        self.db.add(notification)
        await self.db.flush()

        logger.info(
            "heartbeat_notification_created",
            user_id=str(user_id),
            notification_id=str(notification.id),
            priority=priority,
            run_id=run_id,
        )

        return notification

    async def get_by_id(
        self,
        notification_id: UUID,
    ) -> HeartbeatNotification | None:
        """Get notification by ID."""
        result = await self.db.execute(
            select(HeartbeatNotification).where(HeartbeatNotification.id == notification_id)
        )
        return result.scalar_one_or_none()

    async def get_last_for_user(
        self,
        user_id: UUID,
    ) -> HeartbeatNotification | None:
        """Get the most recent notification for a user."""
        result = await self.db.execute(
            select(HeartbeatNotification)
            .where(HeartbeatNotification.user_id == user_id)
            .order_by(HeartbeatNotification.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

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
        result = await self.db.execute(
            select(func.count()).select_from(_history_rows(user_id).subquery())
        )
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
            self.db, _history_rows(user_id), HeartbeatNotification.created_at, day
        )

    async def get_recent_by_user(
        self,
        user_id: UUID,
        limit: int = 5,
        max_age_days: int | None = None,
    ) -> list[HeartbeatNotification]:
        """Get recent notifications for a user (for anti-redundancy).

        Args:
            user_id: User UUID.
            limit: Maximum number of notifications to return.
            max_age_days: When set, only notifications newer than N days are
                returned (ADR-135: the anti-redundancy window is bounded in
                time as well as in count, so a quiet period cannot resurface
                stale topics).

        Returns:
            List of recent HeartbeatNotification (newest first).
        """
        query = select(HeartbeatNotification).where(HeartbeatNotification.user_id == user_id)
        if max_age_days is not None:
            threshold = datetime.now(UTC) - timedelta(days=max_age_days)
            query = query.where(HeartbeatNotification.created_at >= threshold)

        result = await self.db.execute(
            query.order_by(HeartbeatNotification.created_at.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def get_history(
        self,
        user_id: UUID,
        limit: int = 20,
        offset: int = 0,
        criteria: DisplayQuery | None = None,
    ) -> tuple[list[HeartbeatNotification], int]:
        """Get paginated notification history for a user.

        Args:
            user_id: User UUID.
            limit: Page size.
            offset: Page offset.

        Returns:
            Tuple of (notifications, total_count).
        """
        if criteria is not None:
            return await self._display_history(user_id, limit, offset, criteria)
        # The total comes from `count_history_for_user`, never from a second
        # copy of the filter: the hub badge and this page describe one set, and
        # two filters for one figure is how they start disagreeing (ADR-185).
        total = await self.count_history_for_user(user_id)

        result = await self.db.execute(
            select(HeartbeatNotification)
            .where(HeartbeatNotification.user_id == user_id)
            .order_by(HeartbeatNotification.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        notifications = list(result.scalars().all())

        return notifications, total

    async def _display_history(
        self,
        user_id: UUID,
        limit: int,
        offset: int,
        criteria: DisplayQuery,
    ) -> tuple[list[HeartbeatNotification], int]:
        """Display filtering and counting share one owned statement."""
        statement = (
            select(HeartbeatNotification)
            .options(
                load_only(
                    HeartbeatNotification.id,
                    HeartbeatNotification.created_at,
                    HeartbeatNotification.content,
                    HeartbeatNotification.sources_used,
                    HeartbeatNotification.priority,
                    HeartbeatNotification.user_feedback,
                    HeartbeatNotification.trigger,
                    raiseload=True,
                ),
                raiseload("*"),
            )
            .where(HeartbeatNotification.user_id == user_id)
        )
        if criteria.as_of is not None:
            statement = statement.where(HeartbeatNotification.created_at <= criteria.as_of)
        order = (
            HeartbeatNotification.created_at.asc()
            if criteria.sort == "oldest"
            else HeartbeatNotification.created_at.desc()
        )
        return await read_display_page(
            self.db,
            statement.order_by(order, HeartbeatNotification.id.asc()),
            decode=lambda row: row[0],
            query=criteria.q,
            text_of=lambda row: (row.content,),
            limit=limit,
            offset=offset,
            name_key=(
                (lambda row: display_name_key(row.content, row.id))
                if criteria.sort == "name"
                else None
            ),
        )

    async def check_content_hash_exists(
        self,
        user_id: UUID,
        content_hash: str,
        days: int = 7,
        now: datetime | None = None,
    ) -> bool:
        """Check if content hash already exists (exact deduplication).

        Args:
            user_id: User UUID.
            content_hash: SHA256 hash to check.
            days: Lookback period in days.
            now: Current datetime (for testing).

        Returns:
            True if duplicate exists within the lookback period.
        """
        now = now or datetime.now(UTC)
        threshold = now - timedelta(days=days)

        result = await self.db.execute(
            select(func.count()).where(
                and_(
                    HeartbeatNotification.user_id == user_id,
                    HeartbeatNotification.content_hash == content_hash,
                    HeartbeatNotification.created_at >= threshold,
                )
            )
        )
        return (result.scalar() or 0) > 0

    async def update_feedback(
        self,
        notification_id: UUID,
        user_id: UUID,
        feedback: str,
    ) -> bool:
        """Update user feedback on a notification.

        Args:
            notification_id: Notification UUID.
            user_id: User UUID (for ownership check).
            feedback: Feedback value (thumbs_up or thumbs_down).

        Returns:
            True if updated, False if not found or not owned.
        """
        result = await self.db.execute(
            update(HeartbeatNotification)
            .where(
                and_(
                    HeartbeatNotification.id == notification_id,
                    HeartbeatNotification.user_id == user_id,
                )
            )
            .values(user_feedback=feedback, feedback_at=datetime.now(UTC))
        )
        return result.rowcount > 0  # type: ignore[attr-defined, no-any-return]

    async def mark_replied(self, notification_id: UUID, user_id: UUID, at: datetime) -> bool:
        """Keep the instant the person answered a notification, once.

        Conditional on the owner and on the row carrying no instant yet: a later
        message must not move it, and an id from another account touches nothing.

        Args:
            notification_id: The notification the person's message directly followed.
            user_id: Its owner.
            at: When they wrote.

        Returns:
            True when the instant was written; False when the row is not theirs,
            does not exist, or was already answered.
        """
        marked = await self.db.execute(
            update(HeartbeatNotification)
            .where(
                HeartbeatNotification.id == notification_id,
                HeartbeatNotification.user_id == user_id,
                HeartbeatNotification.replied_at.is_(None),
            )
            .values(replied_at=at)
            .returning(HeartbeatNotification.id)
        )
        return marked.scalar_one_or_none() is not None

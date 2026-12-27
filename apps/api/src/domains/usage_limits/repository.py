"""
Usage limits domain repository.

Data access layer for UserUsageLimit with complex JOINs
against users and user_statistics tables.

Phase: evolution — Per-User Usage Limits
Created: 2026-03-21
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import Row, String, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.repository import BaseRepository
from src.domains.chat.models import TokenUsageLog, UserStatistics
from src.domains.usage_limits.models import UserUsageLimit
from src.domains.users.models import User

logger = structlog.get_logger(__name__)


def _build_user_stats_columns() -> list[Any]:
    """Build the shared SELECT columns for user + limits + stats queries.

    Centralizes the column definitions used by both get_all_with_stats
    and get_user_with_stats to avoid duplication (DRY).

    Returns:
        List of SQLAlchemy column expressions.
    """
    # Include cached tokens to match dashboard calculation
    # (dashboard: cycle_prompt + cycle_completion + cycle_cache)
    cycle_tokens = func.coalesce(
        UserStatistics.cycle_prompt_tokens
        + UserStatistics.cycle_completion_tokens
        + UserStatistics.cycle_cached_tokens,
        0,
    )
    total_tokens = func.coalesce(
        UserStatistics.total_prompt_tokens
        + UserStatistics.total_completion_tokens
        + UserStatistics.total_cached_tokens,
        0,
    )

    return [
        User.id.label("user_id"),
        User.email,
        User.full_name,
        User.is_active,
        User.deleted_at,
        User.created_at,
        # Limits config
        UserUsageLimit.token_limit_per_cycle,
        UserUsageLimit.message_limit_per_cycle,
        UserUsageLimit.cost_limit_per_cycle,
        UserUsageLimit.token_limit_absolute,
        UserUsageLimit.message_limit_absolute,
        UserUsageLimit.cost_limit_absolute,
        UserUsageLimit.is_usage_blocked,
        UserUsageLimit.blocked_reason,
        UserUsageLimit.blocked_at,
        UserUsageLimit.blocked_by,
        # Current usage
        cycle_tokens.label("cycle_tokens"),
        func.coalesce(UserStatistics.cycle_messages, 0).label("cycle_messages"),
        # Cost = LLM cost + Google API cost + Image Generation cost
        func.coalesce(
            UserStatistics.cycle_cost_eur
            + UserStatistics.cycle_google_api_cost_eur
            + UserStatistics.cycle_image_generation_cost_eur,
            Decimal("0"),
        ).label("cycle_cost"),
        total_tokens.label("total_tokens"),
        func.coalesce(UserStatistics.total_messages, 0).label("total_messages"),
        func.coalesce(
            UserStatistics.total_cost_eur
            + UserStatistics.total_google_api_cost_eur
            + UserStatistics.total_image_generation_cost_eur,
            Decimal("0"),
        ).label("total_cost"),
        # Cycle tracking
        UserStatistics.current_cycle_start,
    ]


def slot_cycle_share_columns(slot: str) -> list[Any]:
    """What ONE slot spent for the row's account since its cycle began, as two columns.

    Two scalar subqueries over the usage ledger, correlated on the row's account and on
    the cycle start its statistics row states. For an administrator's reading alone: an
    active account's ledger holds thousands of rows per cycle, and the enforcement path
    (``get_user_with_stats``) must never read them.

    Args:
        slot: The configured slot (``token_usage_logs.llm_type``).

    Returns:
        The slot's tokens — prompt, completion and cached, as the cycle counts them — and
        its cost in EUR, labelled ``slot_cycle_tokens`` and ``slot_cycle_cost``.
    """
    of_the_cycle = (
        TokenUsageLog.user_id == User.id,
        TokenUsageLog.llm_type == slot,
        TokenUsageLog.created_at >= UserStatistics.current_cycle_start,
    )
    tokens = select(
        func.coalesce(
            func.sum(
                TokenUsageLog.prompt_tokens
                + TokenUsageLog.completion_tokens
                + TokenUsageLog.cached_tokens
            ),
            0,
        )
    ).where(*of_the_cycle)
    cost = select(func.coalesce(func.sum(TokenUsageLog.cost_eur), Decimal("0"))).where(
        *of_the_cycle
    )
    return [
        tokens.scalar_subquery().label("slot_cycle_tokens"),
        cost.scalar_subquery().label("slot_cycle_cost"),
    ]


class UsageLimitRepository(BaseRepository[UserUsageLimit]):
    """Repository for UserUsageLimit database operations.

    Inherits BaseRepository for generic CRUD. Adds domain-specific queries
    with JOINs against users and user_statistics tables.
    """

    def __init__(self, db: AsyncSession) -> None:
        """Initialize with database session.

        Args:
            db: SQLAlchemy async session.
        """
        super().__init__(db, UserUsageLimit)

    async def get_by_user_id(self, user_id: UUID) -> UserUsageLimit | None:
        """Get limit configuration for a specific user.

        Args:
            user_id: User UUID.

        Returns:
            UserUsageLimit if found, None otherwise.
        """
        stmt = select(UserUsageLimit).where(UserUsageLimit.user_id == user_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_or_create_for_user(self, user_id: UUID) -> UserUsageLimit:
        """Get existing limit record or create one with default settings.

        Handles race conditions via unique constraint — if a concurrent
        request creates the record first, we fetch it.

        Args:
            user_id: User UUID.

        Returns:
            UserUsageLimit record (existing or newly created).
        """
        existing = await self.get_by_user_id(user_id)
        if existing:
            return existing

        # Create with defaults from settings
        limit = UserUsageLimit(
            user_id=user_id,
            token_limit_per_cycle=settings.default_token_limit_per_cycle,
            message_limit_per_cycle=settings.default_message_limit_per_cycle,
            cost_limit_per_cycle=(
                Decimal(str(settings.default_cost_limit_per_cycle_eur))
                if settings.default_cost_limit_per_cycle_eur is not None
                else None
            ),
            token_limit_absolute=settings.default_token_limit_absolute,
            message_limit_absolute=settings.default_message_limit_absolute,
            cost_limit_absolute=(
                Decimal(str(settings.default_cost_limit_absolute_eur))
                if settings.default_cost_limit_absolute_eur is not None
                else None
            ),
        )

        try:
            async with self.db.begin_nested():
                self.db.add(limit)
                await self.db.flush()
            await self.db.refresh(limit)
            logger.info(
                "usage_limit_record_created",
                user_id=str(user_id),
            )
            return limit
        except Exception:
            # Unique constraint race condition — savepoint rolled back, retry fetch
            existing = await self.get_by_user_id(user_id)
            if existing:
                return existing
            raise

    async def get_all_with_stats(
        self,
        page: int,
        page_size: int,
        search: str | None = None,
        blocked_only: bool = False,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> tuple[list[Row[Any]], int]:
        """Get paginated users with limits and usage stats.

        Single query with LEFT JOINs for efficiency. Returns all data needed
        for AdminUserUsageLimitResponse, including current usage from UserStatistics.

        Args:
            page: Page number (1-based).
            page_size: Items per page.
            search: Optional search query (email or name).
            blocked_only: If True, only return manually blocked users.
            sort_by: Column to sort by (email, is_usage_blocked, created_at).
            sort_order: Sort order (asc or desc).

        Returns:
            Tuple of (rows, total_count).
        """
        base_query = (
            select(*_build_user_stats_columns())
            .outerjoin(UserUsageLimit, UserUsageLimit.user_id == User.id)
            .outerjoin(UserStatistics, UserStatistics.user_id == User.id)
            .where(User.is_verified == True)  # noqa: E712 — SQLAlchemy requires ==
        )

        # Apply filters
        if search:
            search_pattern = f"%{search}%"
            base_query = base_query.where(
                or_(
                    User.email.ilike(search_pattern),
                    User.full_name.cast(String).ilike(search_pattern),
                )
            )

        if blocked_only:
            base_query = base_query.where(UserUsageLimit.is_usage_blocked == True)  # noqa: E712

        # Count total
        count_query = select(func.count()).select_from(base_query.subquery())
        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        # Apply dynamic sorting
        sort_map = {
            "email": User.email,
            "is_usage_blocked": UserUsageLimit.is_usage_blocked,
            "created_at": User.created_at,
        }
        sort_column = sort_map.get(sort_by, User.created_at)
        if sort_order.lower() == "asc":
            order_clause = sort_column.asc().nulls_last()
        else:
            order_clause = sort_column.desc().nulls_last()

        # Apply pagination and ordering
        paginated_query = (
            base_query.order_by(order_clause).limit(page_size).offset((page - 1) * page_size)
        )

        result = await self.db.execute(paginated_query)
        rows = list(result.all())

        return rows, total

    async def get_user_with_stats(self, user_id: UUID) -> Row[Any] | None:
        """Get a single user with limits and usage stats.

        Args:
            user_id: User UUID.

        Returns:
            Row with user, limits, and stats data, or None if user not found.
        """
        stmt = (
            select(*_build_user_stats_columns())
            .outerjoin(UserUsageLimit, UserUsageLimit.user_id == User.id)
            .outerjoin(UserStatistics, UserStatistics.user_id == User.id)
            .where(User.id == user_id)
        )

        result = await self.db.execute(stmt)
        return result.one_or_none()

    async def get_users_with_slot_share(
        self, user_ids: Sequence[UUID], slot: str
    ) -> list[Row[Any]]:
        """The usage of some accounts with one slot's share of their cycle, in one statement.

        Args:
            user_ids: The accounts.
            slot: The configured slot whose share of the cycle is read.

        Returns:
            One row per account that exists: the shared usage columns, then
            ``slot_cycle_tokens`` and ``slot_cycle_cost``.
        """
        if not user_ids:
            return []
        stmt = (
            select(*_build_user_stats_columns(), *slot_cycle_share_columns(slot))
            .outerjoin(UserUsageLimit, UserUsageLimit.user_id == User.id)
            .outerjoin(UserStatistics, UserStatistics.user_id == User.id)
            .where(User.id.in_(user_ids))
        )
        result = await self.db.execute(stmt)
        return list(result.all())

    @staticmethod
    def compute_total_pages(total: int, page_size: int) -> int:
        """Compute total number of pages.

        Args:
            total: Total number of items.
            page_size: Items per page.

        Returns:
            Total number of pages (minimum 1).
        """
        return max(1, math.ceil(total / page_size))

"""Weather alert queries: a person's rules, preferences and notified facts.

The firing claim is ONE atomic statement (``INSERT … ON CONFLICT DO NOTHING
RETURNING``): two sweeps reading the same fact race on the person and the fact's
key, and only the winner gets a row back and notifies. A settlement is
conditioned on the row still being ``claimed``, so a late or repeated settle
never rewrites an outcome (ADR-263).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select, true, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import SQLColumnExpression, UnaryExpression

from src.core.repository import BaseRepository
from src.domains.shared.display_queries import display_name_key, read_display_page
from src.domains.shared.display_query import DisplayQuery
from src.domains.weather_alerts.models import (
    FiringStatus,
    WeatherAlertFiring,
    WeatherAlertPreferences,
    WeatherAlertRule,
)
from src.infrastructure.database.day_tally import DayTally, DayWindow, read_day_tally


def _firing_order(
    claimed_at: SQLColumnExpression[datetime], identity: SQLColumnExpression[UUID], *, oldest: bool
) -> tuple[UnaryExpression[datetime], UnaryExpression[UUID]]:
    """Use the same deterministic ordering inside and outside the page slice."""
    if oldest:
        return claimed_at.asc(), identity.asc()
    return claimed_at.desc(), identity.desc()


class WeatherAlertRuleRepository(BaseRepository[WeatherAlertRule]):
    """A person's rules."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, WeatherAlertRule)

    async def list_for_user(
        self, user_id: UUID, *, enabled_only: bool = False
    ) -> list[WeatherAlertRule]:
        """The person's rules, oldest first (the order they were set in).

        Args:
            user_id: The person.
            enabled_only: Only the rules the sweep evaluates.

        Returns:
            The rules, ordered by creation then id.
        """
        query = select(WeatherAlertRule).where(WeatherAlertRule.user_id == user_id)
        if enabled_only:
            query = query.where(WeatherAlertRule.enabled.is_(True))
        rows = await self.db.scalars(
            query.order_by(WeatherAlertRule.created_at, WeatherAlertRule.id)
        )
        return list(rows)

    async def count_for_user(self, user_id: UUID) -> int:
        """How many rules the person keeps, exactly."""
        total = await self.db.scalar(
            select(func.count())
            .select_from(WeatherAlertRule)
            .where(WeatherAlertRule.user_id == user_id)
        )
        return int(total or 0)

    async def get_owned(
        self, user_id: UUID, rule_id: UUID, *, lock: bool = False
    ) -> WeatherAlertRule | None:
        """Read the owned rule, optionally refreshing it under its mutation lock."""
        query = select(WeatherAlertRule).where(
            WeatherAlertRule.id == rule_id, WeatherAlertRule.user_id == user_id
        )
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        rule: WeatherAlertRule | None = await self.db.scalar(query)
        return rule


class WeatherAlertPreferencesRepository(BaseRepository[WeatherAlertPreferences]):
    """A person's preferences (one row, created at the first change)."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, WeatherAlertPreferences)

    async def get_for_user(self, user_id: UUID) -> WeatherAlertPreferences | None:
        """The person's preferences, ``None`` when never changed (the defaults apply)."""
        row: WeatherAlertPreferences | None = await self.db.get(WeatherAlertPreferences, user_id)
        return row

    async def upsert(self, user_id: UUID, changes: dict[str, Any]) -> WeatherAlertPreferences:
        """Apply a change, creating the row with the defaults first if needed.

        Args:
            user_id: The person.
            changes: The fields to set (only those given).

        Returns:
            The stored preferences.
        """
        now = datetime.now(UTC)
        statement = (
            pg_insert(WeatherAlertPreferences)
            .values(user_id=user_id, created_at=now, updated_at=now, **changes)
            .on_conflict_do_update(
                index_elements=[WeatherAlertPreferences.user_id],
                set_={**changes, "updated_at": now},
            )
            .returning(WeatherAlertPreferences)
            .execution_options(populate_existing=True)
        )
        row: WeatherAlertPreferences = (await self.db.scalars(statement)).one()
        return row

    async def enabled_user_ids(self, *, after: UUID | None, limit: int) -> list[UUID]:
        """The people who turned the alerts on, by id, one page after ``after``."""
        query = select(WeatherAlertPreferences.user_id).where(
            WeatherAlertPreferences.enabled.is_(True)
        )
        if after is not None:
            query = query.where(WeatherAlertPreferences.user_id > after)
        rows = await self.db.scalars(query.order_by(WeatherAlertPreferences.user_id).limit(limit))
        return list(rows)


class WeatherAlertFiringRepository(BaseRepository[WeatherAlertFiring]):
    """The facts notified: the claim before the push, the settlement after it, the history."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, WeatherAlertFiring)

    async def claim(self, values: dict[str, Any]) -> UUID | None:
        """Claim a fact for notification, once per person and key.

        Args:
            values: The firing's columns (``user_id`` and ``dedup_key`` included).

        Returns:
            The new firing's id, or ``None`` when the fact was already claimed.
        """
        now = datetime.now(UTC)
        statement = (
            pg_insert(WeatherAlertFiring)
            .values(created_at=now, updated_at=now, claimed_at=now, **values)
            .on_conflict_do_nothing(constraint="uq_weather_alert_firings_user_key")
            .returning(WeatherAlertFiring.id)
        )
        firing_id: UUID | None = await self.db.scalar(statement)
        return firing_id

    async def settle(self, firing_id: UUID, status: FiringStatus) -> bool:
        """Close a claimed firing from the delivery's explicit result.

        Returns:
            True when this call settled it; False when it was no longer claimed.
        """
        now = datetime.now(UTC)
        result = await self.db.execute(
            update(WeatherAlertFiring)
            .where(
                WeatherAlertFiring.id == firing_id,
                WeatherAlertFiring.status == FiringStatus.CLAIMED,
            )
            .values(status=status, settled_at=now, updated_at=now)
            .returning(WeatherAlertFiring.id)
        )
        return result.scalar_one_or_none() is not None

    def _owned(self, user_id: UUID) -> Select[tuple[WeatherAlertFiring]]:
        """The firings counted by the badge and listed in the history."""
        return select(WeatherAlertFiring).where(WeatherAlertFiring.user_id == user_id)

    async def count_for_user(self, user_id: UUID) -> int:
        """The exact total for the Alerts hub badge."""
        count = select(func.count()).select_from(self._owned(user_id).subquery())
        return int((await self.db.execute(count)).scalar_one())

    async def tally_for_user(self, user_id: UUID, day: DayWindow) -> DayTally:
        """The history's exact total and how many fired on the person's ``day``.

        Args:
            user_id: The person.
            day: The person's local day, as instants.

        Returns:
            Both figures, from one statement over the history's own rows.
        """
        return await read_day_tally(
            self.db, self._owned(user_id), WeatherAlertFiring.claimed_at, day
        )

    async def fired_since(
        self, user_id: UUID, since: datetime, *, limit: int
    ) -> tuple[list[WeatherAlertFiring], int]:
        """The person's firings claimed since ``since``, the newest first, and their exact
        total — the history's own rows, for a reader of a window (the feed, ADR-422).

        Args:
            user_id: The person.
            since: The window's start.
            limit: The most rows returned.

        Returns:
            The rows and the total count of the window.
        """
        window = self._owned(user_id).where(WeatherAlertFiring.claimed_at >= since)
        rows = await self.db.execute(
            window.order_by(
                WeatherAlertFiring.claimed_at.desc(), WeatherAlertFiring.id.asc()
            ).limit(limit)
        )
        total = await self.db.scalar(select(func.count()).select_from(window.subquery()))
        return list(rows.scalars().all()), int(total or 0)

    async def page_for_user(
        self,
        user_id: UUID,
        *,
        limit: int,
        offset: int,
        criteria: DisplayQuery = DisplayQuery(),
    ) -> tuple[list[WeatherAlertFiring], int]:
        """A page of the person's history and its exact matching total.

        Args:
            user_id: The person.
            limit: The page size.
            offset: How many newer firings to skip.
            criteria: Display search, ordering and the page's upper instant.

        Returns:
            The page and the total count over the whole history.
        """
        owned_rows = self._owned(user_id)
        if criteria.as_of is not None:
            owned_rows = owned_rows.where(WeatherAlertFiring.claimed_at <= criteria.as_of)
        if criteria.q.strip() or criteria.sort == "name":
            return await self._search_history(owned_rows, criteria, limit=limit, offset=offset)
        owned = owned_rows.cte("weather_firings_owned")
        oldest = criteria.sort == "oldest"
        order_by = _firing_order(owned.c.claimed_at, owned.c.id, oldest=oldest)
        page = select(owned).order_by(*order_by).limit(limit).offset(offset).subquery()
        count = select(func.count().label("total")).select_from(owned).subquery()
        # The count anchors the outer join even past the last page. Only the
        # requested entities cross the wire; skipped history stays in SQL.
        query = (
            select(aliased(WeatherAlertFiring, page), count.c.total)
            .select_from(count.outerjoin(page, true()))
            .order_by(*_firing_order(page.c.claimed_at, page.c.id, oldest=oldest))
        )
        rows = (await self.db.execute(query)).all()
        return [row[0] for row in rows if row[0] is not None], int(rows[0][1])

    async def _search_history(
        self,
        owned: Select[tuple[WeatherAlertFiring]],
        criteria: DisplayQuery,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[WeatherAlertFiring], int]:
        """Apply the same title normalization as the other Alerts histories."""
        return await read_display_page(
            self.db,
            owned.order_by(
                *_firing_order(
                    WeatherAlertFiring.claimed_at,
                    WeatherAlertFiring.id,
                    oldest=criteria.sort == "oldest",
                )
            ),
            decode=lambda row: row[0],
            query=criteria.q,
            text_of=lambda row: (row.title,),
            limit=limit,
            offset=offset,
            name_key=(
                (lambda row: display_name_key(row.title, row.id))
                if criteria.sort == "name"
                else None
            ),
        )

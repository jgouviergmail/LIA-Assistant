"""The feed's health (ADR-422): one card per completed day — its steps and mean heart rate.

A day joins the feed once it is over on the person's wall (owner decision 2026-12-14: completed
days only), with what the health domain counted that day (``compute_kind_daily_breakdown``: its
days cut in the person's zone, steps summed, heart rate averaged). A day with nothing counted
makes no card. Its words say how the day's steps compare with the previous days of its week, and
its picture is that week. Offered while the instance offers health and the person's health has
been received at least once; a card opens the health page.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import ClassVar, Final

from pydantic import JsonValue
from sqlalchemy import exists, select

from src.core.config import settings
from src.core.constants import FEED_HEALTH_SERIES_DAYS
from src.core.local_day import local_midnight, local_today
from src.domains.feed.constants import FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedIllustration, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.health_metrics.models import HealthSample
from src.domains.health_metrics.service import HealthMetricsService
from src.infrastructure.database.session import get_db_context

#: What a card says of a day.
_STEPS: Final = "steps"
_HEART_RATE: Final = "heart_rate"

DailyValues = Mapping[str, Mapping[date, float]]


def _week(day: date) -> list[date]:
    """The days of the week ending on ``day``, the oldest first."""
    return [day - timedelta(days=back) for back in range(FEED_HEALTH_SERIES_DAYS - 1, -1, -1)]


def _against_previous(day: date, steps: Mapping[date, float]) -> int | None:
    """How the day's steps compare with the mean of the previous days of its week, in percent."""
    previous = [steps[other] for other in _week(day)[:-1] if other in steps]
    mean = sum(previous) / len(previous) if previous else 0.0
    value = steps.get(day)
    return round((value - mean) / mean * 100) if value is not None and mean > 0 else None


def health_card(day: date, values: DailyValues, ctx: SourceContext) -> FeedCardDraft:
    """A completed day's card: its steps, its mean heart rate, its week drawn."""
    steps, heart = values[_STEPS], values[_HEART_RATE]
    day_steps = steps.get(day)
    return FeedCardDraft(
        kind=FeedKind.HEALTH,
        item_key=f"day:{day.isoformat()}",
        occurred_at=local_midnight(day, ctx.zone),
        title="",
        facts=(
            FeedFact(
                label_key="health_day",
                values={
                    "date": day.isoformat(),
                    "steps": round(day_steps) if day_steps is not None else None,
                    "heart_rate": heart.get(day),
                    "steps_vs_previous_pct": _against_previous(day, steps),
                },
            ),
        ),
        illustration=FeedIllustration(
            type="health_series",
            data={
                "focus": day.isoformat(),
                "days": [
                    {
                        "date": other.isoformat(),
                        "steps": steps.get(other),
                        "heart_rate": heart.get(other),
                    }
                    for other in _week(day)
                ],
            },
        ),
        target=FeedTarget(type="health"),
    )


class HealthSource(LocalSource):
    """The completed days of the window the person's health was counted on."""

    kind: ClassVar[FeedKind] = FeedKind.HEALTH

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers health and the person's health was ever received."""
        if not settings.health_metrics_enabled:
            return False
        async with get_db_context() as db:
            received = await db.scalar(select(exists().where(HealthSample.user_id == ctx.user.id)))
        return bool(received)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's completed days with something counted, the latest first."""
        today = local_today(ctx.now, ctx.zone)
        first = local_today(ctx.since, ctx.zone)
        # Every day a card draws: the window's days and the week before the first of them.
        span = (today - first).days + FEED_HEALTH_SERIES_DAYS - 1
        values: dict[str, dict[date, float]] = {}
        async with get_db_context() as db:
            service = HealthMetricsService(db)
            for kind in (_STEPS, _HEART_RATE):
                breakdown = await service.compute_kind_daily_breakdown(
                    ctx.user.id, kind, days=span, zone=ctx.zone
                )
                values[kind] = {
                    date.fromisoformat(point["date"]): float(point["value"]) for point in breakdown
                }
        days = sorted(
            {day for series in values.values() for day in series if first <= day < today},
            reverse=True,
        )
        cards = [health_card(day, values, ctx) for day in days]
        return capped(self.kind, cards, len(cards), ctx.cap)

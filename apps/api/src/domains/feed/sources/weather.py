"""The feed's weather (ADR-422): today's and tomorrow's weather, the authorities' warnings, and
the alerts LIA sent.

An update reads the person's place through the weather page's own doors (``read_weather_days``,
``read_weather_page_alerts``: the person-facing place, a fresh shared position else home, the days
served from the cache every account at the place shares; each door files its own consultation and
bills its own act, so the feed files nothing for the weather, and hands back what the act cost,
which the day's and the warning's cards show), and LIA's alerts of the window
(``WeatherAlertFiringRepository.fired_since``). A day is keyed by its date and its role at the
update — each morning brings today's weather anew; an authority's warning, which carries no id, by
a digest of what it is. Offered while the instance serves the weather and the person has a place;
a card opens the weather page.
"""

from __future__ import annotations

import asyncio
import hashlib
from contextlib import suppress
from datetime import date, timedelta
from typing import ClassVar, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, ValidationError

from src.core.local_day import local_midnight, local_today
from src.domains.briefing.schemas import CardStatus, OfficialAlertItem
from src.domains.briefing.weather_page_service import read_weather_days, read_weather_page_alerts
from src.domains.connectors.official_alerts import OfficialAlertsState
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedIllustration, FeedTarget
from src.domains.feed.sources.base import RemoteSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.connected import connected
from src.domains.feed.sources.text import clipped
from src.domains.shared.run_cost import RunCost
from src.domains.users.user_location_service import NoLocationAvailableError, UserLocationService
from src.domains.weather_alerts.models import WeatherAlertFiring
from src.domains.weather_alerts.repository import WeatherAlertFiringRepository
from src.infrastructure.database.session import get_db_context

Role = Literal["today", "tomorrow"]
_PAGE = FeedTarget(type="weather")


class WeatherUnreadable(Exception):
    """The weather of the person's place could not be read."""


class KeptDay(BaseModel):
    """One day of the person's place, as the update read it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    on: date = Field(description="The place's local date.")
    role: Role = Field(description="What the day was at the update: today or tomorrow.")
    low_c: float = Field(description="The day's low, Celsius.")
    high_c: float = Field(description="The day's high, Celsius.")
    condition: str = Field(description="The provider's condition code of the daytime half.")
    words: str = Field(description="The provider's words for it, in the person's language.")
    rain_percent: int | None = Field(description="The chance of rain, when given.")


class KeptWarning(BaseModel):
    """An authority's warning for the person's place."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(min_length=1, description="A digest of what it is: it carries no id.")
    title: str = Field(description="The authority's title, in its language.")
    severity: str = Field(description="The provider's severity scale.")
    event_type: str = Field(description="The provider's event code.")
    starts_at: AwareDatetime = Field(description="When it starts.")
    ends_at: AwareDatetime | None = Field(description="When it ends; None until lifted.")
    source_name: str = Field(description="The issuing authority.")


class KeptFiring(BaseModel):
    """An alert LIA sent the person."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1, description="The firing's id.")
    title: str = Field(description="What LIA said it was.")
    severity: str = Field(description="How severe.")
    event_at: AwareDatetime = Field(description="When the weather does what it warned of.")


class KeptWeather(BaseModel):
    """An update's weather: the days, the warnings (None when unreadable), LIA's alerts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    days: list[KeptDay] = Field(description="Today's and tomorrow's weather.")
    warnings: list[KeptWarning] | None = Field(description="The authorities' warnings.")
    firings: list[KeptFiring] = Field(description="LIA's alerts of the window, newest first.")
    firings_total: int = Field(ge=0, description="The window's exact count of LIA's alerts.")
    days_cost: RunCost | None = Field(
        default=None, description="What reading the days cost the platform, at that update."
    )
    alerts_cost: RunCost | None = Field(
        default=None, description="What reading the warnings cost the platform, at that update."
    )


def _warning(alert: OfficialAlertItem) -> KeptWarning:
    identity = f"{alert.event_type}|{alert.starts_at.isoformat()}|{alert.title}"
    return KeptWarning(
        key=hashlib.sha256(identity.encode()).hexdigest()[:32],
        title=alert.title,
        severity=alert.severity.value,
        event_type=alert.event_type,
        starts_at=alert.starts_at,
        ends_at=alert.ends_at,
        source_name=alert.source_name,
    )


def _firing(row: WeatherAlertFiring) -> KeptFiring:
    return KeptFiring(id=str(row.id), title=row.title, severity=row.severity, event_at=row.event_at)


def day_card(day: KeptDay, ctx: SourceContext, cost: RunCost | None = None) -> FeedCardDraft:
    """A day's card: its weather drawn, its range, its chance of rain, what reading it cost."""
    return FeedCardDraft(
        kind=FeedKind.WEATHER,
        item_key=f"day:{day.on.isoformat()}:{day.role}",
        variant="day",
        occurred_at=local_midnight(day.on, ctx.zone),
        title="",
        excerpt=clipped(day.words, FEED_EXCERPT_MAX_CHARS),
        facts=(
            FeedFact(
                label_key="weather_day",
                values={
                    "on": day.on.isoformat(),
                    "low_c": day.low_c,
                    "high_c": day.high_c,
                    "rain_percent": day.rain_percent,
                },
            ),
        ),
        illustration=FeedIllustration(type="weather", data={"condition": day.condition}),
        target=_PAGE,
        cost=cost,
    )


def warning_card(warning: KeptWarning, cost: RunCost | None = None) -> FeedCardDraft:
    """An authority's warning: its title, how severe, when, who issued it, what reading cost."""
    return FeedCardDraft(
        kind=FeedKind.WEATHER,
        item_key=f"official:{warning.key}",
        variant="warning",
        occurred_at=warning.starts_at,
        title=clipped(warning.title, FEED_TITLE_MAX_CHARS) or "",
        facts=(
            FeedFact(
                label_key="weather_warning",
                values={
                    "severity": warning.severity,
                    "starts_at": warning.starts_at.isoformat(),
                    "ends_at": warning.ends_at.isoformat() if warning.ends_at else None,
                    "source": warning.source_name or None,
                },
            ),
        ),
        target=_PAGE,
        cost=cost,
    )


def firing_card(firing: KeptFiring) -> FeedCardDraft:
    """An alert LIA sent: what it said, how severe, when."""
    return FeedCardDraft(
        kind=FeedKind.WEATHER,
        item_key=f"lia:{firing.id}",
        variant="alert",
        occurred_at=firing.event_at,
        title=clipped(firing.title, FEED_TITLE_MAX_CHARS) or "",
        facts=(
            FeedFact(
                label_key="weather_alert",
                values={"severity": firing.severity, "at": firing.event_at.isoformat()},
            ),
        ),
        target=_PAGE,
    )


class WeatherSource(RemoteSource):
    """The weather of the person's place, its warnings, and LIA's alerts."""

    kind: ClassVar[FeedKind] = FeedKind.WEATHER

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance serves the weather and the person has a place."""
        if not await connected(ctx.user.id, "weather"):
            return False
        async with get_db_context() as db:
            try:
                await UserLocationService(db).get_effective_location(ctx.user)
            except NoLocationAvailableError:
                return False
        return True

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """The days, the warnings and LIA's alerts, read at an update: kept until the next.

        The days and the warnings are two provider reads the update waits on, read TOGETHER:
        one after the other they cost their sum, the feed's slowest source whenever the weather
        cache is cold (2.4 s measured in dev, 2026-12-19). Without its days the weather is not
        kept at all, so unreadable days stop the warnings' read.

        Raises:
            WeatherUnreadable: The days of the person's place could not be read.
        """
        warnings_read = asyncio.create_task(read_weather_page_alerts(ctx.user))
        try:
            days_reading = await read_weather_days(ctx.user)
            if days_reading.status is not CardStatus.OK or days_reading.data is None:
                raise WeatherUnreadable
            alerts = await warnings_read
        finally:
            if not warnings_read.done():
                warnings_read.cancel()
                # The read stopped here is ours: its cancellation is the expected end, never
                # the caller's; whatever stopped this update keeps propagating after it.
                with suppress(asyncio.CancelledError):
                    await warnings_read
        today = local_today(ctx.now, ctx.zone)
        roles: dict[date, Role] = {today: "today", today + timedelta(days=1): "tomorrow"}
        days = [
            KeptDay(
                on=on,
                role=roles[on],
                low_c=day.temp_min_c,
                high_c=day.temp_max_c,
                condition=day.condition_code,
                words=day.description,
                rain_percent=day.precipitation_percent,
            )
            for day in days_reading.data.days
            if (on := date.fromisoformat(day.date_iso)) in roles
        ]
        official = alerts.data.official_alerts if alerts.data is not None else None
        warnings = (
            [_warning(alert) for alert in official.alerts]
            if alerts.status is CardStatus.OK
            and official is not None
            and official.state is not OfficialAlertsState.UNAVAILABLE
            else None
        )
        async with get_db_context() as db:
            rows, total = await WeatherAlertFiringRepository(db).fired_since(
                ctx.user.id, ctx.since, limit=ctx.cap
            )
        return KeptWeather(
            days=days,
            warnings=warnings,
            firings=[_firing(row) for row in rows],
            firings_total=total,
            days_cost=days_reading.cost,
            alerts_cost=alerts.cost,
        ).model_dump(mode="json")

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The kept days not past, the warnings not over, LIA's alerts; warnings unread say so."""
        try:
            answer = KeptWeather.model_validate(kept)
        except ValidationError:
            return SourceResult.unavailable(self.kind)
        today = local_today(ctx.now, ctx.zone)
        days = [day_card(day, ctx, answer.days_cost) for day in answer.days if day.on >= today]
        warnings = [
            warning_card(warning, answer.alerts_cost)
            for warning in answer.warnings or ()
            if warning.ends_at is None or warning.ends_at > ctx.now
        ]
        cards = [*days, *warnings, *(firing_card(firing) for firing in answer.firings)]
        total = len(days) + len(warnings) + answer.firings_total
        result = capped(self.kind, cards, total, ctx.cap)
        if answer.warnings is None:
            return SourceResult(
                kind=self.kind, status=result.status, cards=result.cards, total=None, truncated=True
            )
        return result

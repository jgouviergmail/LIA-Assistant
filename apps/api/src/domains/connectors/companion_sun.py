"""The sun at the person's place, for the companion: what LIA already read of the days to come.

The companion never asks a provider (ADR-294). Its night used to follow fixed civil bands —
night from 22:00 to 05:00 on the account's clock — so a December evening still drew a sun and a
day's light at half past five (owner request 2026-12-11). The provider's daily summaries LIA
already reads (``daily_summary``: one request per point gives ten days) carry each day's sunrise
and sunset: every read of the days at the person's OWN place offers them through one door,
``publish_companion_sun``, and ``read_companion_sun`` gives back the days still to set.

A day's sun says nothing of the place: two instants. They are kept until a day has passed since
the last kept sunset — one read of ten days keeps the night right for ten days, the night after
the last one included — and a newer read only replaces an older one (the weather's keep-newer
rule). A day the provider leaves without a sun time (a polar night or day), or whose times are
impossible, is left out: the companion then falls back to the civil clock, never to a guess.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Final
from uuid import UUID

import structlog
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.core.constants import (
    COMPANION_SUN_CACHE_PREFIX,
    COMPANION_SUN_MAX_DAYS,
    COMPANION_SUN_SHOWN_DAYS,
)
from src.domains.connectors.companion_weather import KEEP_NEWER_SCRIPT
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

#: A day's light lasts less than a day: anything longer is no day's sun.
_DAY: Final = timedelta(days=1)


class CompanionSunDay(BaseModel):
    """One day's sun at the person's place: when it rises and when it sets."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sunrise: AwareDatetime = Field(description="When the sun rises (UTC).")
    sunset: AwareDatetime = Field(description="When it sets, the same day, after it rose (UTC).")

    @model_validator(mode="after")
    def _a_days_light(self) -> CompanionSunDay:
        if not timedelta(0) < self.sunset - self.sunrise < _DAY:
            raise ValueError("a day's sun sets after it rose, within the day")
        return self


def companion_sun_key(user_id: UUID | str) -> str:
    """The Redis key of an account's kept days of sun.

    Args:
        user_id: The account.

    Returns:
        The key, in the declared ``companion:sun`` family (``USER_CACHE``).
    """
    return f"{COMPANION_SUN_CACHE_PREFIX}:{user_id}"


def _instant(value: object) -> datetime | None:
    """An epoch instant of the provider's summary, or None when no datetime holds it."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not isfinite(value):
        return None
    try:
        return datetime.fromtimestamp(value, UTC)
    except OverflowError, OSError, ValueError:
        return None


def sun_days(summaries: object) -> tuple[CompanionSunDay, ...]:
    """Each readable day's sun in the provider's daily summaries, in order, once each.

    Args:
        summaries: What ``get_daily_summaries`` answered: a list of ``daily_summary``
            records, each with ``sunrise`` and ``sunset`` in epoch seconds when the
            provider supplied them. Anything else holds no sun.

    Returns:
        At most ``COMPANION_SUN_MAX_DAYS`` days, the earliest first; a day without both
        times, or with impossible ones, is left out.
    """
    if not isinstance(summaries, list | tuple):
        return ()
    days: dict[datetime, CompanionSunDay] = {}
    for summary in summaries:
        if not isinstance(summary, Mapping):
            continue
        sunrise, sunset = _instant(summary.get("sunrise")), _instant(summary.get("sunset"))
        if sunrise is None or sunset is None or sunrise in days:
            continue
        try:
            days[sunrise] = CompanionSunDay(sunrise=sunrise, sunset=sunset)
        except ValidationError:
            continue
    ordered = sorted(days.values(), key=lambda day: day.sunrise)
    return tuple(ordered[:COMPANION_SUN_MAX_DAYS])


async def publish_companion_sun(
    user_id: UUID, summaries: object, *, now: datetime | None = None
) -> bool:
    """Offer the days one read of the person's own place gave to their companion.

    The one door every reader of the days at the person's place calls (guarded by
    ``test_companion_weather_readers_guard.py``). Never raises: the sun is a by-product of
    the reader's own work, whose outcome it must never change. It says nothing to the
    person's tabs: a page reads its environment every quarter of an hour, and a reader that
    also read the present offers the sun FIRST, so the weather's own signal brings both.

    Args:
        user_id: Whose place was read.
        summaries: The ``get_daily_summaries`` answer, as the reader received it.
        now: The instant of the read (defaults to now).

    Returns:
        True when the days were kept (the read was newer than the kept one).
    """
    instant = now or datetime.now(UTC)
    # A day that set within the last day still says its night is under way.
    days = [day for day in sun_days(summaries) if day.sunset > instant - _DAY]
    if not days:
        return False
    observed_ms = int(instant.timestamp() * 1000)
    keep_ms = int((days[-1].sunset + _DAY - instant) / timedelta(milliseconds=1))
    payload = json.dumps(
        {"observed_ms": observed_ms, "days": [day.model_dump(mode="json") for day in days]}
    )
    try:
        redis = await get_redis_cache()
        kept = await redis.eval(
            KEEP_NEWER_SCRIPT,
            1,
            companion_sun_key(user_id),
            payload,
            observed_ms,
            max(1, keep_ms),
        )
    except Exception as exc:  # noqa: BLE001 - the cache is best-effort here
        logger.debug("companion_sun_keep_failed", error_type=type(exc).__name__)
        return False
    return int(kept or 0) == 1


async def read_companion_sun(user_id: UUID | str, now: datetime) -> list[CompanionSunDay]:
    """The days around now at the person's place: the night's, the light's, and the next.

    Never raises: an absent, unreadable or unreachable value reads as no sun, and the
    companion keeps the civil clock.

    Args:
        user_id: The account.
        now: The instant of the question.

    Returns:
        At most ``COMPANION_SUN_SHOWN_DAYS`` days, earliest first, from the one whose sun set
        within the last day (its night may be under way) to the ones still to come.
    """
    try:
        redis = await get_redis_cache()
        raw = await redis.get(companion_sun_key(user_id))
        if raw is None:
            return []
        stored = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        days = [CompanionSunDay.model_validate(entry) for entry in stored["days"]]
    except Exception as exc:  # noqa: BLE001 - absent and unreadable are the same answer
        logger.debug("companion_sun_read_failed", error_type=type(exc).__name__)
        return []
    around = sorted((day for day in days if day.sunset > now - _DAY), key=lambda day: day.sunrise)
    return around[:COMPANION_SUN_SHOWN_DAYS]

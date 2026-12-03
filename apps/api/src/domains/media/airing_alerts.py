"""The airing alert of a kept film (Media, lot I): what one tick tells one person.

The scheduler leader's sweep (``infrastructure/scheduler/media_airing_alerts_runs.py``) serves
every account that turned the alert on, under the operator's ``MEDIA`` switch read at the tick
and for each person (ADR-280), and files what the register owes the person. What a tick
decides lives here:

1. The person's choices and kept films are read on a short session of its own, closed before
   the guide is asked (ADR-304).
2. Outside their hours (``MEDIA_AIRING_ALERT_START_HOUR``-``_END_HOUR`` on their own clock,
   ``is_within_hour_window``) nothing more is read: the next tick looks again.
3. The guide is read through the ONE airings door. A broadcast not identified yet could be an
   earlier airing: only what starts before the first of them is told (ADR-292), the rest waits
   for a later tick, and an airing told is never moved back.
4. Per kept film, its earliest airing within the lead, not begun, on a TV day of the guide no
   airing of it was told on, is CLAIMED (one conditional ``UPDATE`` that also requires the
   person's opt-in still on) and committed, then sent through the proactive seam, which claims
   and settles the register's action from the delivery's explicit result (ADR-263).

Told once: a crash between the claim and the push leaves the airing claimed and unsent, never
told twice; and a film is told at most once a TV day, so a broadcast the guide re-timed, a
timeshift channel's copy or a second showing that day is the evening the person already knows
of. The notification opens the airing itself: the Media page names it in its address.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.core.config import settings
from src.core.constants import (
    MEDIA_AIRING_ALERT_TASK_TYPE,
    MEDIA_AIRING_ALERTS_MISFIRE_GRACE_SECONDS,
)
from src.core.i18n_media_alerts import airing_body
from src.core.time_utils import resolve_zone
from src.domains.media.countries import country
from src.domains.media.preferences import (
    AlertChoices,
    effective_alert,
    effective_country,
    load_preferences,
)
from src.domains.media.schemas import TvAiringResponse
from src.domains.media.tv_airings import GuideAirings
from src.domains.media.tv_windows import tv_day_bounds, tv_day_of
from src.domains.media.watchlist import claim_airing, kept_for_alerts
from src.domains.shared.markdown_literal import markdown_literal
from src.domains.shared.proactive_sink import send_proactive_notification
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_media import media_airing_alerts_total
from src.infrastructure.proactive.eligibility import is_within_hour_window
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


@dataclass(frozen=True, slots=True)
class KeptFilm:
    """A film of the person's list, and the start of the last airing told of it."""

    id: UUID
    tmdb_id: int
    title: str
    alerted_airing_at: datetime | None


@dataclass(frozen=True, slots=True)
class Person:
    """One opted-in account, as a tick serves it.

    Attributes:
        user: The account (its language, its clock).
        code: The country of the guide their films are looked for in.
        guide_zone: That guide's clock: its TV days, the page's address.
        zone: Their own clock: their hours, and the hour each notification says.
        films: Their kept films.
        alert: How far ahead they are told, and during which of their hours: their own
            choices, else the instance's (``preferences.effective_alert``).
    """

    user: User
    code: str
    guide_zone: ZoneInfo
    zone: ZoneInfo
    films: list[KeptFilm]
    alert: AlertChoices


def within_hours(person: Person, now: datetime) -> bool:
    """Whether the present falls inside the person's hours, on their own clock."""
    return is_within_hour_window(
        now.astimezone(person.zone).hour, person.alert.start_hour, person.alert.end_hour
    )


def _hours_reopen(person: Person, now: datetime) -> datetime:
    """When the person's hours next open, on their own clock (an absolute instant)."""
    local = now.astimezone(person.zone)
    opening = local.replace(hour=person.alert.start_hour, minute=0, second=0, microsecond=0)
    if opening <= local:
        opening += timedelta(days=1)
    return opening.astimezone(now.tzinfo)


def look_gap() -> timedelta:
    """How far apart two looks of the sweep can be, at most.

    Its interval, plus the random spread the scheduler adds to every run (up to its jitter,
    ``jitter_seconds_for``) and the grace it gives a run it could not start on time: the
    next look may come that much later than this one, never more.
    """
    minutes = settings.media_airing_alerts_sweep_interval_minutes
    return timedelta(
        minutes=minutes,
        seconds=jitter_seconds_for(minutes=minutes) + MEDIA_AIRING_ALERTS_MISFIRE_GRACE_SECONDS,
    )


def told_until(person: Person, now: datetime) -> datetime:
    """How far ahead airings are told at this look.

    The person's lead from now. At their LAST look before their hours close, it also
    reaches whatever starts before the first look that can follow the hours' reopening:
    such an airing has no other moment to be told (a film at half past midnight, a lead of
    two hours, hours ending at ten: its two hours fall where nothing is told), so it is
    told now, the evening before, never missed. Nothing further is brought forward: a film
    of the next afternoon is told the next day, no earlier than the person chose.

    « The next look » is the latest it can come (``look_gap``): a look whose successor MAY
    fall past the hours' end is a last look. Two looks may then both reach that far; the
    claim tells a film once a TV day all the same.
    """
    horizon = now + timedelta(hours=person.alert.lead_hours)
    gap = look_gap()
    if within_hours(person, now + gap):
        return horizon
    return max(horizon, _hours_reopen(person, now) + gap)


def tv_day_start(instant: datetime, zone: ZoneInfo) -> datetime:
    """When the guide's TV day of an instant begins (06:00 on the guide's clock)."""
    return tv_day_bounds(tv_day_of(instant, zone), zone)[0]


def due_airing(
    film: KeptFilm,
    airings: Sequence[TvAiringResponse],
    *,
    now: datetime,
    until: datetime,
    guide_zone: ZoneInfo,
) -> TvAiringResponse | None:
    """The airing of a kept film to tell now, if any.

    Args:
        film: The kept film.
        airings: Its upcoming airings in the guide.
        now: The present: an airing begun is no longer told.
        until: The last start told now: the lead's horizon, or sooner where the guide's
            identification stops.
        guide_zone: The guide's clock, on whose TV days a film is told once.

    Returns:
        Its earliest airing starting by ``until``, not begun, on a TV day no airing of the
        film was told on (nor any later one); ``None``.
    """
    for airing in sorted(airings, key=lambda item: item.broadcast.start_at):
        start = airing.broadcast.start_at
        if start <= now or start > until:
            continue
        told = film.alerted_airing_at
        if told is not None and told >= tv_day_start(start, guide_zone):
            continue
        return airing
    return None


def airing_url(airing: TvAiringResponse, guide_zone: ZoneInfo) -> str:
    """The Media page opened on the airing itself (locale-less).

    Its TV day's view on the guide's clock, and the broadcast named by its channel and its
    start, which the page opens in its dialog wherever the view's pages would put it.
    """
    query = urlencode(
        {
            "view": "day",
            "day": tv_day_of(airing.broadcast.start_at, guide_zone).isoformat(),
            "channel": airing.broadcast.channel_id,
            "at": airing.broadcast.start_at.isoformat(),
        }
    )
    return f"{settings.frontend_url}/dashboard/media?{query}"


async def load_person(user_id: UUID) -> Person | str:
    """An opted-in account's choices and kept films, read on one short session.

    Args:
        user_id: The account.

    Returns:
        The person, or why they are not served: ``inactive``, ``opted_out``, or
        ``guide_unread`` for a country the section no longer serves.
    """
    async with get_db_context() as db:
        user = await db.scalar(
            select(User).where(User.id == user_id, User.is_active, User.deleted_at.is_(None))
        )
        if user is None:
            return "inactive"
        preferences = await load_preferences(db, user_id)
        if preferences is None or not preferences.airing_alerts:
            return "opted_out"
        rows = await kept_for_alerts(db, user_id)
    films = [KeptFilm(row.id, row.tmdb_id, row.title, row.alerted_airing_at) for row in rows]
    code = effective_country(preferences, user.language)
    place = country(code)
    if place is None:
        return "guide_unread"
    return Person(
        user=user,
        code=code,
        guide_zone=ZoneInfo(place.zone),
        zone=resolve_zone(user.timezone),
        films=films,
        alert=effective_alert(preferences),
    )


async def tell_airing(
    person: Person, film: KeptFilm, airing: TvAiringResponse, *, run_id: str
) -> None:
    """Claim one airing, then send it; count what came back.

    Args:
        person: Who is told.
        film: The kept film, as they kept it (its title is theirs).
        airing: The airing told.
        run_id: The tick's run, shared with the register.
    """
    start = airing.broadcast.start_at
    async with get_db_context() as db:
        claimed = await claim_airing(
            db,
            item_id=film.id,
            user_id=person.user.id,
            start=start,
            day_start=tv_day_start(start, person.guide_zone),
        )
    if not claimed:
        media_airing_alerts_total.labels(outcome="claim_lost").inc()
        return
    body = airing_body(
        title=markdown_literal(film.title),
        channel=markdown_literal(airing.channel.name),
        start=start,
        zone=person.zone.key,
        url=airing_url(airing, person.guide_zone),
        language=person.user.language,
    )
    async with get_db_context() as db:
        delivered = await send_proactive_notification(
            db=db,
            user=person.user,
            content=body,
            task_type=MEDIA_AIRING_ALERT_TASK_TYPE,
            target_id=str(film.id),
            metadata={"tmdb_id": film.tmdb_id},
            run_id=run_id,
            # They turned the alert on: their instruction, deferred, like the tick's
            # reading of the guide and its decision.
            source="scheduled",
            occurrence=f"{film.id}:{start.isoformat()}",
        )
    media_airing_alerts_total.labels(outcome="delivered" if delivered else "failed").inc()


async def tell_due(person: Person, read: GuideAirings, *, now: datetime, run_id: str) -> str:
    """Tell each kept film's due airing.

    Args:
        person: The person, inside their hours.
        read: The guide's read of their kept films.
        now: The present.
        run_id: The tick's run, shared with the register.

    Returns:
        ``served``; ``not_exact`` when the guide's identification stops within the lead, so
        that what lies past it waits for a later tick.
    """
    horizon = told_until(person, now)
    until = horizon if read.undecided_from is None else min(horizon, read.undecided_from)
    for film in person.films:
        found = read.films.get(film.tmdb_id)
        airing = due_airing(
            film,
            found.airings if found else [],
            now=now,
            until=until,
            guide_zone=person.guide_zone,
        )
        if airing is not None:
            await tell_airing(person, film, airing, run_id=run_id)
    return "served" if until == horizon else "not_exact"


__all__ = [
    "KeptFilm",
    "Person",
    "airing_url",
    "due_airing",
    "load_person",
    "tell_airing",
    "tell_due",
    "tv_day_start",
    "within_hours",
]

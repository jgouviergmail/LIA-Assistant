"""A person's Media choices: read with what they resolve to, changed atomically (lot C).

No row until the first change: a person who never chose reads the defaults (their
language's country, the declared default views, no favourite). A change is ONE upsert
(``ON CONFLICT DO UPDATE``) of the fields the request carries, so two changes made at
once lose neither; a list is written whole, never mutated in place.

The airing alert's lead and hours and the reminder's lead are the person's own once they set
them, the instance's until then (``effective_alert``, ``effective_reminder_lead``): ONE door
for the settings' answer, the sweep and the page. A lead is never shorter than the sweep's
step, which is published as the bound a change is held to.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import MEDIA_AIRING_ALERT_LEAD_HOURS_MIN, MEDIA_REMINDER_LEAD_MINUTES
from src.core.exceptions import raise_invalid_input
from src.core.i18n import normalize_language
from src.core.i18n_types import Language
from src.domains.media.cinema_service import read_work_genres
from src.domains.media.countries import MEDIA_COUNTRIES, default_country_for
from src.domains.media.models import MediaPreferences
from src.domains.media.schemas import (
    MediaCountryResponse,
    MediaPreferencesResponse,
    MediaPreferencesUpdate,
)
from src.domains.media.stream_preferences import stream_genre_choices, validate_stream_genres
from src.domains.media.views import CinemaView, TvView
from src.domains.media.works import WorkKind
from src.domains.users.models import User

#: An explicit null restores the field's documented default (instance, language or both types).
_NULL_RESETS = (
    "stream_kind",
    "country",
    "airing_alert_lead_hours",
    "airing_alert_start_hour",
    "airing_alert_end_hour",
    "reminder_lead_minutes",
)

#: The views a person who never chose reads first.
DEFAULT_TV_VIEW = TvView.PRIME
DEFAULT_CINEMA_VIEW = CinemaView.ALL


def effective_views(preferences: MediaPreferences | None) -> tuple[TvView, CinemaView]:
    """The views a read opens on when it names none: the person's, else the defaults."""
    if preferences is None:
        return DEFAULT_TV_VIEW, DEFAULT_CINEMA_VIEW
    return preferences.tv_view, preferences.cinema_view


def effective_country(preferences: MediaPreferences | None, language: str | None) -> str:
    """The country the section shows: the one chosen, else the language's default."""
    if preferences is not None and preferences.country:
        return preferences.country
    return default_country_for(normalize_language(language))


@dataclass(frozen=True, slots=True)
class AlertChoices:
    """When a person is told of an airing: how far ahead, and during which of their hours."""

    lead_hours: int
    start_hour: int
    end_hour: int


def alert_lead_hours_min() -> int:
    """The shortest lead a person may choose: the sweep's step, in whole hours.

    A lead shorter than the step between two looks could let an airing start before any
    look falls inside it; the settings' matrix holds the instance's own lead to the same.
    """
    step = ceil(settings.media_airing_alerts_sweep_interval_minutes / 60)
    return max(MEDIA_AIRING_ALERT_LEAD_HOURS_MIN, step)


def effective_alert(preferences: MediaPreferences | None) -> AlertChoices:
    """The person's own lead and hours where they set them, the instance's elsewhere."""
    lead = preferences.airing_alert_lead_hours if preferences else None
    start = preferences.airing_alert_start_hour if preferences else None
    end = preferences.airing_alert_end_hour if preferences else None
    # The hours are a pair: one alone names no window, so the instance's stands.
    own_hours = start is not None and end is not None
    return AlertChoices(
        lead_hours=max(
            lead if lead is not None else settings.media_airing_alert_lead_hours,
            alert_lead_hours_min(),
        ),
        start_hour=(
            start if own_hours and start is not None else settings.media_airing_alert_start_hour
        ),
        end_hour=end if own_hours and end is not None else settings.media_airing_alert_end_hour,
    )


def effective_reminder_lead(preferences: MediaPreferences | None) -> int:
    """How long before a broadcast « Remind me » rings: the person's own, else the instance's."""
    own = preferences.reminder_lead_minutes if preferences else None
    return own if own is not None else MEDIA_REMINDER_LEAD_MINUTES


def _response(
    preferences: MediaPreferences | None, language: str | None
) -> MediaPreferencesResponse:
    alert = effective_alert(preferences)
    return MediaPreferencesResponse(
        country=effective_country(preferences, language),
        country_chosen=preferences.country if preferences else None,
        tv_view=effective_views(preferences)[0],
        cinema_view=effective_views(preferences)[1],
        favorite_channels=list(preferences.favorite_channels) if preferences else [],
        countries=[
            MediaCountryResponse(code=served.code, zone=served.zone)
            for served in MEDIA_COUNTRIES.values()
        ],
        reminder_lead_minutes=effective_reminder_lead(preferences),
        airing_alerts=preferences.airing_alerts if preferences else False,
        airing_alert_lead_hours=alert.lead_hours,
        airing_alert_lead_hours_min=alert_lead_hours_min(),
        airing_alert_start_hour=alert.start_hour,
        airing_alert_end_hour=alert.end_hour,
        favorite_tv_genres=list(preferences.favorite_tv_genres) if preferences else [],
        favorite_cinema_genres=list(preferences.favorite_cinema_genres) if preferences else [],
        stream_view=preferences.stream_view if preferences else "all",
        stream_kind=preferences.stream_kind if preferences else None,
        favorite_stream_platforms=(
            list(preferences.favorite_stream_platforms) if preferences else []
        ),
        favorite_stream_movie_genres=(
            list(preferences.favorite_stream_movie_genres) if preferences else []
        ),
        favorite_stream_tv_genres=(
            list(preferences.favorite_stream_tv_genres) if preferences else []
        ),
    )


async def load_preferences(db: AsyncSession, user_id: UUID) -> MediaPreferences | None:
    """The person's row, or ``None`` before their first change."""
    found = await db.execute(select(MediaPreferences).where(MediaPreferences.user_id == user_id))
    return found.scalar_one_or_none()


async def opted_in_accounts(db: AsyncSession, *, after: UUID | None, limit: int) -> list[UUID]:
    """The active accounts that turned the airing alert on, one page in id order.

    Args:
        db: A session.
        after: The last id of the previous page; ``None`` for the first.
        limit: How many to read.

    Returns:
        The ids, ascending.
    """
    query = (
        select(MediaPreferences.user_id)
        .join(User, User.id == MediaPreferences.user_id)
        .where(
            MediaPreferences.airing_alerts.is_(True),
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    )
    if after is not None:
        query = query.where(MediaPreferences.user_id > after)
    found = await db.execute(query.order_by(MediaPreferences.user_id).limit(limit))
    return list(found.scalars().all())


async def read_preferences(
    db: AsyncSession, user_id: UUID, language: str | None
) -> MediaPreferencesResponse:
    """The person's choices and what they resolve to.

    Args:
        db: A session.
        user_id: Whose choices.
        language: Their language (the default country follows it).

    Returns:
        The choices.
    """
    return _response(await load_preferences(db, user_id), language)


def _refuse_a_lead_no_look_can_honour(change: MediaPreferencesUpdate) -> None:
    """Refuse an alert lead shorter than the sweep's step: the published bound, enforced.

    Raises:
        ValidationError: The lead asked is under ``alert_lead_hours_min()``.
    """
    lead = change.airing_alert_lead_hours
    if lead is not None and lead < alert_lead_hours_min():
        raise_invalid_input(
            "The airing alert's lead is shorter than the instance can honour",
            field="airing_alert_lead_hours",
            minimum=alert_lead_hours_min(),
        )


def _replaced_columns(change: MediaPreferencesUpdate) -> list[str]:
    """The columns a change replaces on a row that exists.

    A view or a list sent as null is no change; a value of ``_NULL_RESETS`` sent as
    null IS one: it returns to its documented default.
    """
    carried = change.model_fields_set
    kept_when_null = (
        ("tv_view", change.tv_view),
        ("cinema_view", change.cinema_view),
        ("favorite_channels", change.favorite_channels),
        ("airing_alerts", change.airing_alerts),
        ("favorite_tv_genres", change.favorite_tv_genres),
        ("favorite_cinema_genres", change.favorite_cinema_genres),
        ("stream_view", change.stream_view),
        ("favorite_stream_platforms", change.favorite_stream_platforms),
        ("favorite_stream_movie_genres", change.favorite_stream_movie_genres),
        ("favorite_stream_tv_genres", change.favorite_stream_tv_genres),
    )
    replaced = [name for name, value in kept_when_null if name in carried and value is not None]
    replaced.extend(name for name in _NULL_RESETS if name in carried)
    return replaced


def _first_row(user_id: UUID, change: MediaPreferencesUpdate, now: datetime) -> dict[str, object]:
    """The row a first change writes: what it carries, the defaults elsewhere.

    Every list is a new one, never the request's own object mutated later.
    """
    return {
        "user_id": user_id,
        "country": change.country,
        "tv_view": change.tv_view or DEFAULT_TV_VIEW,
        "cinema_view": change.cinema_view or DEFAULT_CINEMA_VIEW,
        "favorite_channels": list(change.favorite_channels or []),
        "airing_alerts": bool(change.airing_alerts),
        "airing_alert_lead_hours": change.airing_alert_lead_hours,
        "airing_alert_start_hour": change.airing_alert_start_hour,
        "airing_alert_end_hour": change.airing_alert_end_hour,
        "reminder_lead_minutes": change.reminder_lead_minutes,
        "favorite_tv_genres": [genre.value for genre in change.favorite_tv_genres or []],
        "favorite_cinema_genres": list(change.favorite_cinema_genres or []),
        "stream_view": change.stream_view or "all",
        "stream_kind": change.stream_kind,
        "favorite_stream_platforms": [
            platform.value for platform in change.favorite_stream_platforms or []
        ],
        "favorite_stream_movie_genres": list(change.favorite_stream_movie_genres or []),
        "favorite_stream_tv_genres": list(change.favorite_stream_tv_genres or []),
        "created_at": now,
        "updated_at": now,
    }


async def prepare_stream_genres(
    change: MediaPreferencesUpdate,
    language: Language,
) -> dict[WorkKind, frozenset[int]]:
    """Fetch only requested genre references before a write session is opened."""
    result: dict[WorkKind, frozenset[int]] = {}
    for kind, choices in stream_genre_choices(change).items():
        if choices:
            result[kind] = frozenset(genre.id for genre in await read_work_genres(kind, language))
    return result


async def update_preferences(
    db: AsyncSession,
    user_id: UUID,
    language: str | None,
    change: MediaPreferencesUpdate,
    *,
    known_stream_genres: Mapping[WorkKind, frozenset[int]] | None = None,
) -> MediaPreferencesResponse:
    """Change the fields the request carries, atomically.

    Args:
        db: A session (the caller's request commits it).
        user_id: Whose choices.
        language: Their language.
        change: The fields to change; ``country: null`` follows the language again, and
            an alert or reminder value sent as null follows the instance's again.
        known_stream_genres: Detached references read before opening this session. Nonempty
            Stream genre choices cannot be written without a reference for their namespace.

    Returns:
        The choices after the change.

    Raises:
        ValidationError: The alert lead asked is shorter than the sweep can honour.
    """
    _refuse_a_lead_no_look_can_honour(change)
    validate_stream_genres(change, known_stream_genres or {})
    now = datetime.now(UTC)
    insert = pg_insert(MediaPreferences).values(**_first_row(user_id, change, now))
    await db.execute(
        insert.on_conflict_do_update(
            index_elements=[MediaPreferences.user_id],
            set_={
                **{name: insert.excluded[name] for name in _replaced_columns(change)},
                "updated_at": now,
            },
        )
    )
    await db.flush()
    db.expire_all()
    return _response(await load_preferences(db, user_id), language)

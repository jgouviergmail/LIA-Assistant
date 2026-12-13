"""The TV guide as the API reads it: one view of a country's active generation (lot C).

A guide is read channel by channel, so it is paged by CHANNEL: the page's channels come
from the filtered selection with their exact total (``count() over ()``, the same
statement), and each carries every broadcast of the view (ADR-185).

What a view selects is decided once: ``live``, ``day``, ``tomorrow`` and ``grid`` are
windows over absolute instants (``tv_windows.query_window``); ``prime`` and ``late`` are
lot A's rules (``select_prime`` / ``select_late``) applied to the evening's start and stop
columns alone, the selected ids then filtered and paged in SQL — one implementation of
each rule. A generation never changes, so an evening's selection is remembered per
generation (bounded, ``MEDIA_TV_EVENING_MEMO_MAX``) and bound as ONE array parameter,
whatever the number of channels.

A read is several statements, and a refresh may switch the generation between two of
them (deleting the old one): ``guide_snapshot`` opens the session a read runs on in
REPEATABLE READ, so every statement sees the generation the read began on, whole.
"""

from __future__ import annotations

from collections import OrderedDict, defaultdict
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import (
    ColumnElement,
    Time,
    and_,
    any_,
    cast,
    false,
    func,
    literal,
    or_,
    select,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    MEDIA_TMDB_POSTER_SIZE,
    MEDIA_TV_EVENING_MEMO_MAX,
    MEDIA_TV_GUIDE_CHANNELS_PAGE_DEFAULT,
    MEDIA_TV_LIST_SYNOPSIS_CHARS,
    MEDIA_TV_SEARCH_MAX_CHARS,
)
from src.core.i18n_types import iso_639_1_code
from src.domains.media.countries import MediaCountry, country
from src.domains.media.models import (
    MediaTitleMatch,
    MediaTvBroadcast,
    MediaTvChannel,
    MediaTvGeneration,
)
from src.domains.media.schemas import (
    GuideState,
    SourceAttribution,
    TvBroadcastBriefResponse,
    TvBroadcastDetailResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    TvChannelScheduleResponse,
    TvChannelsResponse,
    TvFilmMatchResponse,
    TvGuideResponse,
)
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_repository import active_generation
from src.domains.media.tv_sources import TvSource, tv_source
from src.domains.media.tv_windows import (
    SLICE_BOUNDS,
    TimeSlice,
    covered_days,
    evening_bounds,
    query_window,
    select_late,
    select_prime,
    view_day,
)
from src.domains.media.urls import guide_image_url, tmdb_image_url
from src.domains.media.views import TvView
from src.domains.shared.text_normalization import normalize_search_text
from src.infrastructure.database.session import get_db_context

_ELLIPSIS: Final = "…"
_UUIDS: Final = ARRAY(PG_UUID(as_uuid=True))

#: What an evening's selection is remembered under: the generation, the view, the TV
#: day and the channel filter (the only things it depends on).
_EveningKey = tuple[UUID, TvView, date, frozenset[str]]
_EVENINGS: OrderedDict[_EveningKey, tuple[UUID, ...]] = OrderedDict()


@dataclass(frozen=True, slots=True)
class GuideQuery:
    """What a guide read asks for."""

    country: str
    view: TvView
    day: date | None = None
    channels: frozenset[str] = frozenset()
    genres: frozenset[TvGenre] = frozenset()
    slices: frozenset[TimeSlice] = frozenset()
    search: str | None = None
    offset: int = 0
    limit: int = MEDIA_TV_GUIDE_CHANNELS_PAGE_DEFAULT


@dataclass(frozen=True, slots=True)
class ActiveGuide:
    """A declared country's guide: its source, calendar and active generation (if any)."""

    source: TvSource
    place: MediaCountry
    zone: ZoneInfo
    generation: MediaTvGeneration | None


@dataclass(frozen=True, slots=True)
class _Slot:
    """The columns a view's rule reads (``tv_windows.Timed``)."""

    id: UUID
    channel_id: UUID
    start_at: datetime
    stop_at: datetime


@asynccontextmanager
async def guide_snapshot() -> AsyncIterator[AsyncSession]:
    """A session whose statements all read ONE snapshot (the ``rag_spaces`` precedent).

    Yields:
        A REPEATABLE READ session, closed (and its connection returned) at exit.
    """
    async with get_db_context() as db:
        await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        yield db


def _attribution(source: TvSource) -> SourceAttribution:
    return SourceAttribution(name=source.attribution_name, url=source.attribution_url)


async def active_guide(db: AsyncSession, code: str) -> ActiveGuide | None:
    source, place = tv_source(code), country(code)
    if source is None or place is None:
        return None
    generation = await active_generation(db, place.code)
    return ActiveGuide(source=source, place=place, zone=ZoneInfo(place.zone), generation=generation)


def channel_response(row: MediaTvChannel, country_code: str) -> TvChannelResponse:
    return TvChannelResponse(
        source_id=row.source_id,
        name=row.name,
        logo_url=guide_image_url(country_code, row.logo_url),
        rank=row.rank,
    )


def _synopsis(description: str | None) -> tuple[str | None, bool]:
    """The description cut for a list at a word boundary, and whether it was cut."""
    if description is None or len(description) <= MEDIA_TV_LIST_SYNOPSIS_CHARS:
        return description, False
    cut = description[:MEDIA_TV_LIST_SYNOPSIS_CHARS]
    head = cut.rsplit(" ", 1)[0] if " " in cut else cut
    return head.rstrip(" ,;:.") + _ELLIPSIS, True


def _film(match: MediaTitleMatch | None) -> TvFilmMatchResponse | None:
    if match is None or match.tmdb_id is None:
        return None
    return TvFilmMatchResponse(
        tmdb_id=match.tmdb_id,
        title=match.title,
        year=match.release_year,
        vote_average=match.vote_average,
        vote_count=match.vote_count,
        poster_url=tmdb_image_url(MEDIA_TMDB_POSTER_SIZE, match.poster_path),
    )


def broadcast_response(
    row: MediaTvBroadcast, channel_id: str, country_code: str, match: MediaTitleMatch | None
) -> TvBroadcastResponse:
    synopsis, cut = _synopsis(row.description)
    return TvBroadcastResponse(
        channel_id=channel_id,
        start_at=row.start_at,
        stop_at=row.stop_at,
        title=row.title,
        subtitle=row.subtitle,
        synopsis=synopsis,
        synopsis_cut=cut,
        categories=list(row.categories),
        genre=row.genre,
        image_url=guide_image_url(country_code, row.image_url),
        age_rating=row.age_rating,
        rating=row.rating_value,
        star_rating=row.star_rating,
        season=row.season,
        episode=row.episode,
        year=row.year,
        countries=list(row.countries),
        is_new=row.is_new,
        is_rerun=row.is_rerun,
        has_subtitles=row.has_subtitles,
        audio_described=row.audio_described,
        film=_film(match),
    )


def match_join(language: str) -> ColumnElement[bool]:
    return and_(
        MediaTitleMatch.language == language,
        MediaTitleMatch.match_key == MediaTvBroadcast.match_key,
        MediaTitleMatch.tmdb_id.is_not(None),
    )


def _among(ids: Sequence[UUID]) -> ColumnElement[bool]:
    """The broadcasts of an id set, bound as ONE array parameter whatever its size."""
    if not ids:
        return false()
    return MediaTvBroadcast.id == any_(literal(list(ids), _UUIDS))


def _slice_condition(slices: frozenset[TimeSlice], zone: ZoneInfo) -> ColumnElement[bool]:
    """The broadcasts starting, in the country's wall time, inside one of the slices."""
    wall = cast(func.timezone(zone.key, MediaTvBroadcast.start_at), Time)
    conditions: list[ColumnElement[bool]] = []
    for slice_ in slices:
        start, end = SLICE_BOUNDS[slice_]
        if start < end:
            conditions.append(and_(wall >= start, wall < end))
        else:  # the night wraps midnight
            conditions.append(or_(wall >= start, wall < end))
    return or_(*conditions) if conditions else true()


def _filters(query: GuideQuery, guide: ActiveGuide) -> list[ColumnElement[bool]]:
    filters: list[ColumnElement[bool]] = []
    if query.channels:
        filters.append(MediaTvChannel.source_id.in_(sorted(query.channels)))
    if query.genres:
        filters.append(MediaTvBroadcast.genre.in_(sorted(query.genres)))
    if query.slices:
        filters.append(_slice_condition(query.slices, guide.zone))
    needle = normalize_search_text((query.search or "").strip())[:MEDIA_TV_SEARCH_MAX_CHARS]
    if needle:
        filters.append(MediaTvBroadcast.search_folded.contains(needle, autoescape=True))
    return filters


def _remembered(key: _EveningKey) -> tuple[UUID, ...] | None:
    chosen = _EVENINGS.get(key)
    if chosen is not None:
        _EVENINGS.move_to_end(key)
    return chosen


def _remember(key: _EveningKey, chosen: tuple[UUID, ...]) -> None:
    _EVENINGS[key] = chosen
    _EVENINGS.move_to_end(key)
    while len(_EVENINGS) > MEDIA_TV_EVENING_MEMO_MAX:
        _EVENINGS.popitem(last=False)


async def _evening_ids(
    db: AsyncSession,
    query: GuideQuery,
    guide: ActiveGuide,
    generation: MediaTvGeneration,
    day: date,
) -> tuple[UUID, ...]:
    """``prime`` and ``late``: lot A's rule on every channel's evening, as an id set."""
    key: _EveningKey = (generation.id, query.view, day, query.channels)
    remembered = _remembered(key)
    if remembered is not None:
        return remembered
    start, end = evening_bounds(day, guide.zone)
    statement = (
        select(
            MediaTvBroadcast.id,
            MediaTvBroadcast.channel_id,
            MediaTvBroadcast.start_at,
            MediaTvBroadcast.stop_at,
        )
        .join(MediaTvChannel, MediaTvChannel.id == MediaTvBroadcast.channel_id)
        .where(
            MediaTvBroadcast.generation_id == generation.id,
            MediaTvBroadcast.start_at < end,
            MediaTvBroadcast.stop_at > start,
        )
        .order_by(MediaTvBroadcast.channel_id, MediaTvBroadcast.start_at, MediaTvBroadcast.id)
    )
    if query.channels:
        statement = statement.where(MediaTvChannel.source_id.in_(sorted(query.channels)))
    evening: dict[str, list[_Slot]] = defaultdict(list)
    for row in await db.execute(statement):
        evening[str(row.channel_id)].append(
            _Slot(row.id, row.channel_id, row.start_at, row.stop_at)
        )
    prime = select_prime(evening, guide.place, guide.zone)
    if query.view is TvView.PRIME:
        chosen = tuple(slot.id for slot in prime.values())
    else:
        late = select_late(evening, prime, guide.place, guide.zone, day)
        chosen = tuple(slot.id for slots in late.values() for slot in slots)
    _remember(key, chosen)
    return chosen


def _unguided_day(query: GuideQuery, now: datetime) -> date:
    """The day an answer with no guide names: read in the country's zone, else UTC's."""
    entry = country(query.country)
    zone = ZoneInfo(entry.zone) if entry is not None else ZoneInfo("UTC")
    return view_day(query.view, now=now, zone=zone, day=query.day)


async def _selection(
    db: AsyncSession,
    query: GuideQuery,
    guide: ActiveGuide,
    generation: MediaTvGeneration,
    *,
    now: datetime,
    day: date,
) -> ColumnElement[bool]:
    if query.view in (TvView.PRIME, TvView.LATE):
        return _among(await _evening_ids(db, query, guide, generation, day))
    if query.view is TvView.LIVE:
        return and_(MediaTvBroadcast.start_at <= now, MediaTvBroadcast.stop_at > now)
    start, end = query_window(query.view, now=now, zone=guide.zone, day=day)
    return and_(MediaTvBroadcast.start_at < end, MediaTvBroadcast.stop_at > start)


async def read_guide(db: AsyncSession, query: GuideQuery, *, now: datetime) -> TvGuideResponse:
    """One view of a country's guide, paged by channel.

    Args:
        db: A session (reads only; ``guide_snapshot`` gives one that sees ONE snapshot).
        query: What is asked.
        now: The present.

    Returns:
        The view; ``state`` says when there is nothing to show yet, or nothing at all.
    """
    guide = await active_guide(db, query.country)
    if guide is None:
        return _empty(query, GuideState.UNAVAILABLE, now, None)
    day = view_day(query.view, now=now, zone=guide.zone, day=query.day)
    window = query_window(query.view, now=now, zone=guide.zone, day=day)
    generation = guide.generation
    if generation is None:
        return _empty(query, GuideState.PREPARING, now, guide, day=day, window=window)
    selection = await _selection(db, query, guide, generation, now=now, day=day)
    where = [MediaTvBroadcast.generation_id == generation.id, selection, *_filters(query, guide)]
    channels, total = await _channel_page(db, where, query)
    schedules = await _schedules(db, where, channels, guide, query.view, now=now)
    return TvGuideResponse(
        country=guide.place.code,
        zone=guide.place.zone,
        view=query.view,
        state=GuideState.READY,
        day=day,
        days=covered_days(generation.coverage_end, now=now, zone=guide.zone),
        window_start=window[0],
        window_end=window[1],
        now=now,
        channels=schedules,
        total_channels=total,
        offset=query.offset,
        limit=query.limit,
        genres_available=generation.categorized_count > 0,
        source=_attribution(guide.source),
    )


def _empty(
    query: GuideQuery,
    state: GuideState,
    now: datetime,
    guide: ActiveGuide | None,
    *,
    day: date | None = None,
    window: tuple[datetime, datetime] | None = None,
) -> TvGuideResponse:
    return TvGuideResponse(
        country=guide.place.code if guide else query.country.strip().upper()[:2],
        zone=guide.place.zone if guide else None,
        view=query.view,
        state=state,
        day=day or _unguided_day(query, now),
        days=[],
        window_start=window[0] if window else now,
        window_end=window[1] if window else now,
        now=now,
        channels=[],
        total_channels=0,
        offset=query.offset,
        limit=query.limit,
        genres_available=False,
        source=_attribution(guide.source) if guide else None,
    )


async def _channel_page(
    db: AsyncSession, where: Sequence[ColumnElement[bool]], query: GuideQuery
) -> tuple[list[MediaTvChannel], int]:
    """The page's channels and how many the view holds, from ONE filtered statement."""
    matching = (
        select(MediaTvBroadcast.channel_id)
        .join(MediaTvChannel, MediaTvChannel.id == MediaTvBroadcast.channel_id)
        .where(*where)
        .distinct()
        .subquery()
    )
    page = await db.execute(
        select(MediaTvChannel, func.count().over().label("total"))
        .join(matching, matching.c.channel_id == MediaTvChannel.id)
        .order_by(MediaTvChannel.rank.asc().nulls_last(), MediaTvChannel.name, MediaTvChannel.id)
        .offset(query.offset)
        .limit(query.limit)
    )
    rows = page.all()
    if rows:
        return [row[0] for row in rows], int(rows[0].total)
    if query.offset == 0:
        return [], 0
    # Past the last page: no row carries the total, so it is counted on its own.
    total = await db.scalar(select(func.count()).select_from(matching))
    return [], int(total or 0)


async def _schedules(
    db: AsyncSession,
    where: Sequence[ColumnElement[bool]],
    channels: list[MediaTvChannel],
    guide: ActiveGuide,
    view: TvView,
    *,
    now: datetime,
) -> list[TvChannelScheduleResponse]:
    if not channels:
        return []
    ids = [channel.id for channel in channels]
    rows = await db.execute(
        select(MediaTvBroadcast, MediaTitleMatch)
        .join(MediaTvChannel, MediaTvChannel.id == MediaTvBroadcast.channel_id)
        .outerjoin(MediaTitleMatch, match_join(guide.source.language))
        .where(*where, MediaTvBroadcast.channel_id.in_(ids))
        .order_by(MediaTvBroadcast.start_at, MediaTvBroadcast.id)
    )
    code = guide.place.code
    by_channel: dict[UUID, list[TvBroadcastResponse]] = defaultdict(list)
    source_ids = {channel.id: channel.source_id for channel in channels}
    for broadcast, match in rows.tuples():
        by_channel[broadcast.channel_id].append(
            broadcast_response(broadcast, source_ids[broadcast.channel_id], code, match)
        )
    following = await _following(db, ids, guide.generation, now) if view is TvView.LIVE else {}
    return [
        TvChannelScheduleResponse(
            channel=channel_response(channel, code),
            broadcasts=by_channel.get(channel.id, []),
            following=following.get(channel.id),
        )
        for channel in channels
    ]


async def _following(
    db: AsyncSession,
    channel_ids: list[UUID],
    generation: MediaTvGeneration | None,
    now: datetime,
) -> dict[UUID, TvBroadcastBriefResponse]:
    """What airs next on each channel (the live view)."""
    if generation is None:
        return {}
    rows = await db.execute(
        select(
            MediaTvBroadcast.channel_id,
            MediaTvBroadcast.title,
            MediaTvBroadcast.start_at,
            MediaTvBroadcast.stop_at,
            MediaTvBroadcast.genre,
        )
        .where(
            MediaTvBroadcast.generation_id == generation.id,
            MediaTvBroadcast.channel_id.in_(channel_ids),
            MediaTvBroadcast.start_at > now,
        )
        .distinct(MediaTvBroadcast.channel_id)
        .order_by(MediaTvBroadcast.channel_id, MediaTvBroadcast.start_at, MediaTvBroadcast.id)
    )
    return {
        row.channel_id: TvBroadcastBriefResponse(
            title=row.title, start_at=row.start_at, stop_at=row.stop_at, genre=row.genre
        )
        for row in rows
    }


async def read_channels(db: AsyncSession, code: str) -> TvChannelsResponse:
    """Every channel of a country's guide, main ones first."""
    guide = await active_guide(db, code)
    if guide is None:
        return TvChannelsResponse(
            country=code.strip().upper()[:2], state=GuideState.UNAVAILABLE, channels=[]
        )
    if guide.generation is None:
        return TvChannelsResponse(
            country=guide.place.code,
            zone=guide.place.zone,
            state=GuideState.PREPARING,
            channels=[],
            source=_attribution(guide.source),
        )
    rows = await db.scalars(
        select(MediaTvChannel)
        .where(MediaTvChannel.generation_id == guide.generation.id)
        .order_by(MediaTvChannel.rank.asc().nulls_last(), MediaTvChannel.name, MediaTvChannel.id)
    )
    return TvChannelsResponse(
        country=guide.place.code,
        zone=guide.place.zone,
        state=GuideState.READY,
        channels=[channel_response(channel, guide.place.code) for channel in rows],
        source=_attribution(guide.source),
    )


async def read_broadcast(
    db: AsyncSession, code: str, channel_source_id: str, start_at: datetime
) -> TvBroadcastDetailResponse | None:
    """One broadcast, named by its channel's source id and its start (stable across
    generations), or ``None`` when the active generation has none."""
    guide = await active_guide(db, code)
    if guide is None or guide.generation is None:
        return None
    row = (
        await db.execute(
            select(MediaTvBroadcast, MediaTvChannel, MediaTitleMatch)
            .join(MediaTvChannel, MediaTvChannel.id == MediaTvBroadcast.channel_id)
            .outerjoin(MediaTitleMatch, match_join(guide.source.language))
            .where(
                MediaTvBroadcast.generation_id == guide.generation.id,
                MediaTvChannel.source_id == channel_source_id,
                MediaTvBroadcast.start_at == start_at,
            )
            .order_by(MediaTvBroadcast.id)
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    broadcast, channel, match = row
    code = guide.place.code
    return TvBroadcastDetailResponse(
        broadcast=broadcast_response(broadcast, channel.source_id, code, match),
        channel=channel_response(channel, code),
        description=broadcast.description,
        credits={role: list(names) for role, names in broadcast.credits.items()},
        language=iso_639_1_code(guide.source.language),
    )

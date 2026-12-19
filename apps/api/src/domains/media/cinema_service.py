"""The cinema of a country, read from TMDB in a person's language (design 2026-11-26).

Four rules, each the reason for a line below:

- **The instance's connector decides** (ADR-307): TMDB is keyless, so whether it
  serves is asked of ``keyless_unavailable_reason`` — the administrator's switch and
  the platform key — before anything else, cache hits included: switching it off
  takes effect on the next read. The question is a short read on a session that
  closes before TMDB is called (ADR-304).
- **Public answers are cached for the instance** (family ``media:tmdb``, GLOBAL):
  the PROJECTION only, read back through validation, so an entry that no longer
  fits the model is a miss. A hit takes no claim; a miss is built once across
  workers (``run_shared_flight`` with owner liveness: the others wait while the
  owner builds). « No such film » is an answer, published for
  ``MEDIA_TMDB_NOT_FOUND_TTL_SECONDS``; a TMDB failure is never a cached answer:
  it is recorded for ``MEDIA_TMDB_FAILURE_TTL_SECONDS`` for the waiters of the build
  that met it alone, so they say it at once instead of asking TMDB again, while a
  new request retries.
- **A failure raises** (``CinemaUnavailable``, ``TmdbError``): an outage is never
  « nothing showing » (ADR-303). Redis failing only costs the cache.
- **A cut is stated** (ADR-185): a list longer than the pages read says so
  (``complete=False``), and a view's films are all returned for the caller to page.
- **A film's origin is read when a view is narrowed to one, never before** (lot O): a
  list gives the original language only, so the country is each film's own record,
  kept a month (it never changes) and asked a few at a time for the films nobody asked
  yet. A film whose origin could not be read is COUNTED (``origin_unread``), never read
  as « not from there ».
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Final, Literal
from zoneinfo import ZoneInfo

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.exceptions import RedisError

from src.core.constants import (
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_DETAIL_TTL_SECONDS,
    MEDIA_TMDB_LIST_TTL_SECONDS,
    MEDIA_TMDB_NOT_FOUND_TTL_SECONDS,
    MEDIA_TMDB_ORIGIN_CONCURRENCY,
    MEDIA_TMDB_ORIGIN_TTL_SECONDS,
    MEDIA_TMDB_REFERENCE_TTL_SECONDS,
    TMDB_NOW_PLAYING_PAGES_MAX,
)
from src.core.i18n import get_locale_for_language
from src.core.i18n_types import Language, iso_639_1_code
from src.domains.connectors.clients.tmdb_client import (
    REASON_NOT_FOUND,
    REASON_UNREADABLE,
    TmdbClient,
    TmdbError,
)
from src.domains.connectors.keyless import keyless_unavailable_reason
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.repository import ConnectorRepository
from src.domains.media.cinema import (
    TMDB_FALLBACK_LANGUAGE,
    CinemaLists,
    Film,
    FilmDetail,
    film_detail_from,
    films_from,
    genres_from,
    release_week,
    select_view,
    total_pages,
    total_results,
    with_genres,
)
from src.domains.media.cinema_origins import (
    CinemaOrigin,
    FilmOrigin,
    comes_from,
    origin_countries_from,
)
from src.domains.media.countries import require_country as _declared
from src.domains.media.tmdb_cache import cached as _cached
from src.domains.media.tmdb_cache import write_cached as _write
from src.domains.media.tmdb_values import whole
from src.domains.media.views import CinemaView
from src.domains.media.works import WorkKind
from src.domains.shared.text_normalization import normalize_search_text
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

RegionList = Literal["now_playing", "upcoming"]
#: What a detail appends: one request carries what the page shows.
_DETAIL_APPEND: Final = "credits,videos,release_dates,translations"


class CinemaUnavailable(Exception):
    """The instance's TMDB connector does not serve; ``reason`` is a keyless reason."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Genre(BaseModel):
    """A TMDB film genre, named in a language."""

    model_config = ConfigDict(frozen=True)

    id: int = Field(description="TMDB's genre id.")
    name: str = Field(description="Its name in the requested language.")


class FilmSearch(BaseModel):
    """A title searched at TMDB: the first films found, and how many it found."""

    model_config = ConfigDict(frozen=True)

    films: tuple[Film, ...] = Field(description="The films found, most relevant first.")
    total: int = Field(description="How many films TMDB found for the title, exactly.")


class _CachedList(BaseModel):
    """A region's list, read whole (or as far as the pages read), as it is cached."""

    model_config = ConfigDict(frozen=True)

    films: tuple[Film, ...] = Field(description="The films, in TMDB's order.")
    complete: bool = Field(description="Whether every page TMDB lists was read.")


class _CachedGenres(BaseModel):
    model_config = ConfigDict(frozen=True)

    genres: tuple[Genre, ...] = Field(description="The genres, in TMDB's order.")
    complete: bool = Field(
        description="Every provider entry was readable; required for preference validation."
    )


class _CachedDetail(BaseModel):
    model_config = ConfigDict(frozen=True)

    detail: FilmDetail | None = Field(
        description="The film's projection; none when TMDB knows no such film."
    )


@dataclass(frozen=True, slots=True)
class CinemaListing:
    """One view of a country's cinema: every film of it, and the calendar it used."""

    view: CinemaView
    country: str
    today: date
    week_start: date
    week_end: date
    films: tuple[Film, ...]
    complete: bool
    #: Films left out of an origin's cut because their origin could not be read.
    origin_unread: int = 0


def tmdb_locale(language: Language) -> str:
    """TMDB's ``language`` parameter: the BCP 47 locale (``fr-FR``, ``zh-CN``)."""
    return get_locale_for_language(language)


async def tmdb_unavailable_reason() -> str | None:
    """Why the instance's TMDB connector does not serve, or ``None`` when it does.

    A short read on a session closed before any request leaves (ADR-304).
    """
    async with get_db_context() as db:
        return await keyless_unavailable_reason(ConnectorRepository(db), ConnectorType.TMDB)


async def ensure_tmdb_available() -> None:
    """Check the instance's connector before any catalogue cache hit or source read."""
    reason = await tmdb_unavailable_reason()
    if reason is not None:
        raise CinemaUnavailable(reason)


async def _pages(
    tmdb: TmdbClient, path: str, params: dict[str, str | int], pages: range
) -> list[dict[str, object]]:
    """Several pages side by side; the first failure cancels the others and is raised."""
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(tmdb.get(path, {**params, "page": page})) for page in pages]
    except ExceptionGroup as failed:
        refused = failed.subgroup(TmdbError)
        if refused is None:
            raise
        raise refused.exceptions[0] from None
    return [task.result() for task in tasks]


async def _read_region_list(name: RegionList, *, region: str, tmdb_language: str) -> _CachedList:
    path = f"/movie/{name}"
    params: dict[str, str | int] = {"language": tmdb_language, "region": region}
    async with TmdbClient() as tmdb:
        first = await tmdb.get(path, {**params, "page": 1})
        listed = total_pages(first)
        rest = await _pages(
            tmdb, path, params, range(2, min(listed, TMDB_NOW_PLAYING_PAGES_MAX) + 1)
        )
    films = [film for payload in (first, *rest) for film in films_from(payload)]
    return _CachedList(films=tuple(films), complete=listed <= TMDB_NOW_PLAYING_PAGES_MAX)


async def _region_list(name: RegionList, *, region: str, tmdb_language: str) -> _CachedList:
    return await _cached(
        f"{MEDIA_TMDB_CACHE_PREFIX}:list:{name}:{tmdb_language}:{region}",
        _CachedList,
        lambda _list: MEDIA_TMDB_LIST_TTL_SECONDS,
        lambda: _read_region_list(name, region=region, tmdb_language=tmdb_language),
    )


def _origin_key(tmdb_id: int) -> str:
    return f"{MEDIA_TMDB_CACHE_PREFIX}:origin:{tmdb_id}"


async def _kept_origins(tmdb_ids: Sequence[int]) -> dict[int, FilmOrigin]:
    """The origins already kept, read in one round trip; Redis failing keeps none."""
    if not tmdb_ids:
        return {}
    try:
        raws = await (await get_redis_cache()).mget([_origin_key(i) for i in tmdb_ids])
    except RedisError as error:
        logger.warning("media_tmdb_cache_unreadable", error_type=type(error).__name__)
        return {}
    kept: dict[int, FilmOrigin] = {}
    for tmdb_id, raw in zip(tmdb_ids, raws, strict=True):
        if raw is None:
            continue
        try:
            kept[tmdb_id] = FilmOrigin.model_validate_json(raw)
        except ValidationError:
            logger.debug("media_tmdb_cache_entry_stale", model=FilmOrigin.__name__)
    return kept


def _origin_from(payload: Mapping[str, object], identifier: int) -> FilmOrigin | None:
    """Distinguish source absence from an unreadable or mismatched origin response."""
    if "id" in payload and whole(payload["id"]) != identifier:
        return None
    sources = [
        payload[key]
        for key in ("origin_country", "production_countries")
        if isinstance(payload.get(key), list)
    ]
    if not sources:
        return None
    countries = origin_countries_from(payload)
    if not countries and any(sources):
        return None
    return FilmOrigin(countries=countries)


async def _asked_origins(
    tmdb_ids: Sequence[int], *, client: TmdbClient | None = None
) -> dict[int, FilmOrigin]:
    """The origins TMDB gives now, a few side by side; a film it does not answer for is absent.

    Each origin is kept as soon as it is read: a read cut short (a person leaving, a timeout)
    still leaves what it learned to the next one, which then asks only what is left. One
    film's failure never costs the others': the caller counts what is missing. The client
    counts and logs each failure by its bounded reason.
    """
    asked: dict[int, FilmOrigin] = {}
    room = asyncio.Semaphore(MEDIA_TMDB_ORIGIN_CONCURRENCY)

    async def ask(tmdb: TmdbClient, tmdb_id: int) -> None:
        async with room:
            try:
                payload = await tmdb.get(f"/movie/{tmdb_id}", {})
            except TmdbError:
                return
        origin = _origin_from(payload, tmdb_id)
        if origin is None:
            return
        asked[tmdb_id] = origin
        await _write(_origin_key(tmdb_id), origin, MEDIA_TMDB_ORIGIN_TTL_SECONDS)

    scope = nullcontext(client) if client is not None else TmdbClient()
    async with scope as tmdb, asyncio.TaskGroup() as group:
        for tmdb_id in tmdb_ids:
            group.create_task(ask(tmdb, tmdb_id))
    return asked


async def read_film_origins(
    tmdb_ids: Sequence[int], *, client: TmdbClient | None = None
) -> dict[int, FilmOrigin]:
    """Each film's countries of origin: those kept, the others asked of TMDB and kept.

    Args:
        tmdb_ids: TMDB's ids of the films.
        client: Optional authorized job client owned by the caller.

    Returns:
        The origin of every film that has one known; a film TMDB could not be asked about
        is absent, for the caller to count.
    """
    if client is None:
        await ensure_tmdb_available()
    known = await _kept_origins(tmdb_ids)
    missing = [tmdb_id for tmdb_id in dict.fromkeys(tmdb_ids) if tmdb_id not in known]
    if not missing:
        return known
    return {**known, **await _asked_origins(missing, client=client)}


async def _from_origin(
    films: Sequence[Film], origin: CinemaOrigin | None
) -> tuple[tuple[Film, ...], int]:
    """The films that come from an origin, and how many could not be placed."""
    if origin is None:
        return tuple(films), 0
    origins = await read_film_origins([film.tmdb_id for film in films])
    kept = tuple(
        film
        for film in films
        if (found := origins.get(film.tmdb_id)) is not None
        and comes_from(origin, found.countries, film.original_language)
    )
    return kept, sum(1 for film in films if film.tmdb_id not in origins)


def _country_today(zone: str, now: datetime | None) -> date:
    return (now or datetime.now(UTC)).astimezone(ZoneInfo(zone)).date()


async def read_cinema_view(
    view: CinemaView,
    *,
    country_code: str,
    language: Language,
    genre_ids: frozenset[int] = frozenset(),
    origin: CinemaOrigin | None = None,
    now: datetime | None = None,
) -> CinemaListing:
    """Every film of one view of a country's cinema.

    Args:
        view: The view.
        country_code: A declared country (``FR``).
        language: The person's language (titles and synopses).
        genre_ids: TMDB genre ids; a film carrying any of them is kept (none: no filter).
        origin: Where the films kept come from (none: no filter). Their origin is read
            for the films the genres left, and a film whose origin could not be read is
            counted on the listing.
        now: The instant the view is computed for (the country's date follows from it).

    Returns:
        The listing.

    Raises:
        CinemaUnavailable: The instance's TMDB connector does not serve.
        TmdbError: TMDB did not answer.
        ValueError: The country is not declared.
    """
    place = _declared(country_code)
    await ensure_tmdb_available()
    tmdb_language = tmdb_locale(language)
    now_playing = await _region_list("now_playing", region=place.code, tmdb_language=tmdb_language)
    upcoming = (
        await _region_list("upcoming", region=place.code, tmdb_language=tmdb_language)
        if view is CinemaView.UPCOMING
        else _CachedList(films=(), complete=True)
    )
    today = _country_today(place.zone, now)
    lists = CinemaLists(
        now_playing=now_playing.films,
        upcoming=upcoming.films,
        today=today,
        release_weekday=place.release_weekday,
    )
    week_start, week_end = release_week(today, place.release_weekday)
    films, origin_unread = await _from_origin(
        with_genres(select_view(view, lists), genre_ids), origin
    )
    return CinemaListing(
        view=view,
        country=place.code,
        today=today,
        week_start=week_start,
        week_end=week_end,
        films=films,
        complete=now_playing.complete and upcoming.complete,
        origin_unread=origin_unread,
    )


async def _read_detail(
    tmdb_id: int,
    *,
    region: str,
    language: Language,
    tmdb_language: str,
    official_only: bool = False,
) -> _CachedDetail:
    spoken = iso_639_1_code(language)
    videos = ",".join(dict.fromkeys((spoken, TMDB_FALLBACK_LANGUAGE, "null")))
    try:
        async with TmdbClient() as tmdb:
            payload = await tmdb.get(
                f"/movie/{tmdb_id}",
                {
                    "language": tmdb_language,
                    "append_to_response": _DETAIL_APPEND,
                    "include_video_language": videos,
                },
            )
    except TmdbError as error:
        if error.reason == REASON_NOT_FOUND:
            return _CachedDetail(detail=None)
        raise
    detail = film_detail_from(payload, region=region, language=spoken, official_only=official_only)
    if detail is None or detail.film.tmdb_id != tmdb_id:
        raise TmdbError(REASON_UNREADABLE)
    return _CachedDetail(detail=detail)


def _detail_ttl(cached: _CachedDetail) -> int:
    return (
        MEDIA_TMDB_DETAIL_TTL_SECONDS
        if cached.detail is not None
        else MEDIA_TMDB_NOT_FOUND_TTL_SECONDS
    )


async def read_film_detail(
    tmdb_id: int, *, country_code: str, language: Language, official_only: bool = False
) -> FilmDetail | None:
    """One film, as the page and the assistant show it.

    Args:
        tmdb_id: TMDB's id of the film.
        country_code: A declared country (its release date and certification).
        language: The person's language.
        official_only: Stream's stricter trailer policy, included in the cache identity.

    Returns:
        The detail, or ``None`` when TMDB knows no such film.

    Raises:
        CinemaUnavailable: The instance's TMDB connector does not serve.
        TmdbError: TMDB did not answer.
        ValueError: The country is not declared.
    """
    place = _declared(country_code)
    await ensure_tmdb_available()
    tmdb_language = tmdb_locale(language)
    cached = await _cached(
        f"{MEDIA_TMDB_CACHE_PREFIX}:detail:{tmdb_id}:{tmdb_language}:{place.code}"
        + (":official" if official_only else ""),
        _CachedDetail,
        _detail_ttl,
        lambda: _read_detail(
            tmdb_id,
            region=place.code,
            language=language,
            tmdb_language=tmdb_language,
            official_only=official_only,
        ),
        accept=lambda item: item.detail is None or item.detail.film.tmdb_id == tmdb_id,
    )
    return cached.detail


async def _read_genres(tmdb_language: str, kind: WorkKind = "movie") -> _CachedGenres:
    async with TmdbClient() as tmdb:
        payload = await tmdb.get(f"/genre/{kind}/list", {"language": tmdb_language})
    rows = payload.get("genres")
    pairs = genres_from(rows)
    return _CachedGenres(
        genres=tuple(Genre(id=genre_id, name=name) for genre_id, name in pairs),
        complete=isinstance(rows, list) and bool(rows) and len(pairs) == len(rows),
    )


async def read_genres(language: Language) -> tuple[Genre, ...]:
    """TMDB's film genres, named in the person's language.

    Args:
        language: The person's language.

    Returns:
        The genres, in TMDB's order.

    Raises:
        CinemaUnavailable: The instance's TMDB connector does not serve.
        TmdbError: TMDB did not answer.
    """
    return (await _genres_reference("movie", language, strict=False)).genres


async def read_work_genres(kind: WorkKind, language: Language) -> tuple[Genre, ...]:
    """Read the source's genre reference in its own namespace, reusing Cinema's cache.

    Args:
        kind: Movie or TV provider namespace.
        language: Interface language, mapped only at the provider boundary.

    Returns:
        Localized official genres, retaining provider order.

    Raises:
        CinemaUnavailable: The instance connector is unavailable.
        TmdbError: The provider reference cannot be read.
    """
    cached = await _genres_reference(kind, language, strict=True)
    if not cached.complete:
        raise TmdbError(REASON_UNREADABLE)
    return cached.genres


async def read_genre_names(kind: WorkKind, language: Language) -> Mapping[int, str]:
    """TMDB's genres of one namespace by id, named in the person's language, for display.

    Cinema's cached reference: what TMDB could name is named, a partial reference included
    (a list naming its works' genres shows what it can).

    Args:
        kind: The namespace: a film's genres or a series'.
        language: The person's language.

    Returns:
        Each genre's name by its TMDB id.

    Raises:
        CinemaUnavailable: The instance's TMDB connector does not serve.
        TmdbError: TMDB did not answer.
    """
    reference = await _genres_reference(kind, language, strict=False)
    return {genre.id: genre.name for genre in reference.genres}


async def _genres_reference(kind: WorkKind, language: Language, *, strict: bool) -> _CachedGenres:
    """Share source/cache identity while distinguishing displayable from complete references."""
    await ensure_tmdb_available()
    tmdb_language = tmdb_locale(language)
    namespace = "genres" if kind == "movie" else "genres:tv"
    cached = await _cached(
        f"{MEDIA_TMDB_CACHE_PREFIX}:{namespace}:{tmdb_language}",
        _CachedGenres,
        lambda _genres: MEDIA_TMDB_REFERENCE_TTL_SECONDS,
        lambda: _read_genres(tmdb_language, kind),
        accept=lambda item: not strict or item.complete,
    )
    return cached


async def _read_search(query: str, *, region: str, tmdb_language: str) -> FilmSearch:
    async with TmdbClient() as tmdb:
        payload = await tmdb.get(
            "/search/movie",
            {
                "query": query,
                "language": tmdb_language,
                "region": region,
                "include_adult": "false",
                "page": 1,
            },
        )
    return FilmSearch(films=tuple(films_from(payload)), total=total_results(payload))


async def search_films(query: str, *, country_code: str, language: Language) -> FilmSearch:
    """Films TMDB finds for a title, as the assistant reads them.

    The search is cached by a digest of the normalized title: a person's words never
    name a key, and two spellings of one title share their answer.

    Args:
        query: The title asked for (bounded by the caller).
        country_code: A declared country (its release dates).
        language: The person's language.

    Returns:
        The first page TMDB serves, most relevant first, and its exact total.

    Raises:
        CinemaUnavailable: The instance's TMDB connector does not serve.
        TmdbError: TMDB did not answer.
        ValueError: The country is not declared.
    """
    place = _declared(country_code)
    await ensure_tmdb_available()
    tmdb_language = tmdb_locale(language)
    # Folded and its spaces collapsed: « ␣Dune␣␣» and « dune » are one title.
    folded = " ".join(normalize_search_text(query).split())
    digest = hashlib.sha256(folded.encode("utf-8")).hexdigest()[:32]
    return await _cached(
        f"{MEDIA_TMDB_CACHE_PREFIX}:search:{tmdb_language}:{place.code}:{digest}",
        FilmSearch,
        lambda _search: MEDIA_TMDB_LIST_TTL_SECONDS,
        lambda: _read_search(folded, region=place.code, tmdb_language=tmdb_language),
    )

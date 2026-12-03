"""Series detail projection alongside the existing Cinema movie projection."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.constants import (
    MEDIA_CINEMA_CAST_MAX,
    MEDIA_CINEMA_CERTIFICATION_MAX_CHARS,
    MEDIA_CINEMA_DIRECTORS_MAX,
    MEDIA_CINEMA_PRODUCERS_MAX,
    MEDIA_CINEMA_TEXT_MAX_CHARS,
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_DETAIL_TTL_SECONDS,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TMDB_NOT_FOUND_TTL_SECONDS,
)
from src.core.i18n_types import Language, iso_639_1_code
from src.domains.connectors.clients.tmdb_client import (
    REASON_NOT_FOUND,
    REASON_UNREADABLE,
    TmdbClient,
    TmdbError,
)
from src.domains.media.cinema import (
    TMDB_FALLBACK_LANGUAGE,
    choose_trailer,
    genres_from,
    overview_from,
    people_from,
    runtime_minutes,
)
from src.domains.media.cinema_service import ensure_tmdb_available, read_film_detail, tmdb_locale
from src.domains.media.countries import require_country
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_offers import read_availability
from src.domains.media.stream_projection import stream_film, stream_work_from
from src.domains.media.tmdb_cache import cached
from src.domains.media.tmdb_values import items, mapping, text, whole
from src.domains.media.works import WorkRef


def _certification(payload: Mapping[str, object], country: str) -> str | None:
    for item in items(mapping(payload.get("content_ratings")).get("results")):
        entry = mapping(item)
        if entry.get("iso_3166_1") == country:
            return text(entry.get("rating"), MEDIA_CINEMA_CERTIFICATION_MAX_CHARS)
    return None


def _count(raw: object) -> int | None:
    """Read an exact source count only when it fits the published numeric representation."""
    value = whole(raw)
    return value if value is not None and 0 <= value <= MEDIA_TMDB_ID_MAX else None


def series_detail_from(
    payload: Mapping[str, object], *, country: str, language: Language
) -> WorkDetail:
    """Project the typed series detail without borrowing another country's rating.

    Args:
        payload: Series details with credits, videos, content_ratings and translations.
        country: Region for availability and age classification.
        language: Interface language, independent of the region.

    Returns:
        Bounded source facts, preserving absent duration and the synopsis language.

    Raises:
        TmdbError: The response does not identify a readable series.
    """
    genres = genres_from(payload.get("genres"))
    work = stream_work_from(
        {**payload, "genre_ids": [i for i, _ in genres]}, kind="tv", language=language
    )
    if work is None:
        raise TmdbError(REASON_UNREADABLE)
    spoken = iso_639_1_code(language)
    synopsis, synopsis_language = overview_from(payload, spoken)
    credits = mapping(payload.get("credits"))
    runtimes = [
        value
        for raw in items(payload.get("episode_run_time"))
        if (value := runtime_minutes(raw)) is not None
    ]
    return WorkDetail(
        work=work.model_copy(update={"overview": synopsis, "overview_language": synopsis_language}),
        genres=tuple(name for _, name in genres),
        tagline=text(payload.get("tagline"), MEDIA_CINEMA_TEXT_MAX_CHARS),
        certification=_certification(payload, country),
        cast=people_from(
            items(credits.get("cast")), role_key="character", limit=MEDIA_CINEMA_CAST_MAX
        ),
        creators=people_from(
            items(payload.get("created_by")), role_key=None, limit=MEDIA_CINEMA_DIRECTORS_MAX
        ),
        producers=people_from(
            items(credits.get("crew")),
            role_key=None,
            job="Producer",
            limit=MEDIA_CINEMA_PRODUCERS_MAX,
        ),
        episode_runtime_minutes=runtimes[0] if len(set(runtimes)) == 1 else None,
        last_episode_runtime_minutes=runtime_minutes(
            mapping(payload.get("last_episode_to_air")).get("runtime")
        ),
        seasons=_count(payload.get("number_of_seasons")),
        episodes=_count(payload.get("number_of_episodes")),
        trailer=choose_trailer(
            items(mapping(payload.get("videos")).get("results")), spoken, official_only=True
        ),
    )


class _CachedSeries(BaseModel):
    """Only metadata is cached for the detail lifetime, never regional offers."""

    model_config = ConfigDict(frozen=True)
    detail: WorkDetail | None = Field(description="Source metadata; none for an explicit 404 only.")


async def _read_series(ref: WorkRef, country: str, language: Language) -> _CachedSeries:
    spoken = iso_639_1_code(language)
    try:
        async with TmdbClient() as client:
            payload = await client.get(
                f"/tv/{ref.tmdb_id}",
                {
                    "language": tmdb_locale(language),
                    "append_to_response": "credits,videos,content_ratings,translations",
                    "include_video_language": ",".join(
                        dict.fromkeys((spoken, TMDB_FALLBACK_LANGUAGE, "null"))
                    ),
                },
            )
    except TmdbError as error:
        if error.reason == REASON_NOT_FOUND:
            return _CachedSeries(detail=None)
        raise
    detail = series_detail_from(payload, country=country, language=language)
    if detail.work.ref != ref:
        raise TmdbError(REASON_UNREADABLE)
    return _CachedSeries(detail=detail)


async def _metadata(ref: WorkRef, country: str, language: Language) -> WorkDetail | None:
    if ref.kind == "tv":
        result = await cached(
            f"{MEDIA_TMDB_CACHE_PREFIX}:stream:detail:{ref.key}:{country}:{language}",
            _CachedSeries,
            lambda item: (
                MEDIA_TMDB_DETAIL_TTL_SECONDS
                if item.detail is not None
                else MEDIA_TMDB_NOT_FOUND_TTL_SECONDS
            ),
            lambda: _read_series(ref, country, language),
            accept=lambda item: item.detail is None or item.detail.work.ref == ref,
        )
        return result.detail
    detail = await read_film_detail(
        ref.tmdb_id, country_code=country, language=language, official_only=True
    )
    if detail is None:
        return None
    try:
        work = stream_film(detail.film, language=detail.overview_language).model_copy(
            update={"origin_countries": detail.origin_countries}
        )
    except ValidationError as error:
        raise TmdbError(REASON_UNREADABLE) from error
    return WorkDetail(
        work=work,
        genres=detail.genres,
        tagline=detail.tagline,
        certification=detail.certification,
        cast=detail.cast,
        directors=detail.directors,
        producers=detail.producers,
        trailer=detail.trailer,
        runtime_minutes=detail.runtime_minutes,
    )


async def read_work_detail(ref: WorkRef, *, country: str, language: Language) -> WorkDetail | None:
    """Read metadata and current offers independently, preserving metadata during an outage.

    Args:
        ref: Typed work to read.
        country: Declared Media region.
        language: Interface/source language, independent of region.

    Returns:
        The compact detail, or none only for a provider-confirmed absent work.

    Raises:
        CinemaUnavailable: The connector no longer serves, including cache hits.
        TmdbError: Metadata was unreadable or unavailable; offer failures are explicit in the result.
    """
    country = require_country(country).code
    await ensure_tmdb_available()
    detail = await _metadata(ref, country, language)
    if detail is None:
        return None
    try:
        availability = await read_availability(ref, country=country)
    except TmdbError:
        return detail.model_copy(update={"availability_unavailable": True})
    return detail.model_copy(
        update={"work": detail.work.model_copy(update={"availability": availability})}
    )

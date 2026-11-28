"""The cinema as the API serves it: the service's projections, paged, with image paths.

An unavailable connector is STATED on the listing (``state``, with the connector's
reason, ADR-292): a person reads « the cinema is not set up here », never an empty list;
a TMDB failure is raised to the router (an error, never « nothing showing »).
"""

from __future__ import annotations

from datetime import datetime

from src.core.constants import (
    MEDIA_TMDB_BACKDROP_SIZE,
    MEDIA_TMDB_POSTER_SIZE,
    MEDIA_TMDB_PROFILE_SIZE,
)
from src.core.i18n_types import Language
from src.domains.media.cinema import Film, FilmDetail, Person
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import CinemaUnavailable, read_cinema_view
from src.domains.media.schemas import (
    CinemaFilmDetailResponse,
    CinemaFilmResponse,
    CinemaPageResponse,
    CinemaPersonResponse,
    CinemaState,
    CinemaTrailerResponse,
)
from src.domains.media.urls import tmdb_image_url
from src.domains.media.views import CinemaView


def film_response(film: Film) -> CinemaFilmResponse:
    """A film as a listing shows it."""
    return CinemaFilmResponse(
        tmdb_id=film.tmdb_id,
        title=film.title,
        original_title=film.original_title,
        original_language=film.original_language,
        release_date=film.release_date,
        overview=film.overview,
        genre_ids=list(film.genre_ids),
        vote_average=film.vote_average,
        vote_count=film.vote_count,
        poster_url=tmdb_image_url(MEDIA_TMDB_POSTER_SIZE, film.poster_path),
        backdrop_url=tmdb_image_url(MEDIA_TMDB_BACKDROP_SIZE, film.backdrop_path),
    )


def _person(person: Person) -> CinemaPersonResponse:
    return CinemaPersonResponse(
        name=person.name,
        role=person.role,
        photo_url=tmdb_image_url(MEDIA_TMDB_PROFILE_SIZE, person.profile_path),
    )


def detail_response(detail: FilmDetail) -> CinemaFilmDetailResponse:
    """One film as its page shows it."""
    trailer = detail.trailer
    return CinemaFilmDetailResponse(
        film=film_response(detail.film),
        overview_language=detail.overview_language,
        runtime_minutes=detail.runtime_minutes,
        genres=list(detail.genres),
        tagline=detail.tagline,
        regional_release=detail.regional_release,
        regional_release_kind=detail.regional_release_kind,
        certification=detail.certification,
        directors=[_person(person) for person in detail.directors],
        producers=[_person(person) for person in detail.producers],
        origin_countries=list(detail.origin_countries),
        cast=[_person(person) for person in detail.cast],
        trailer=(
            CinemaTrailerResponse(
                url=trailer.url,
                name=trailer.name,
                kind=trailer.kind,
                language=trailer.language,
                official=trailer.official,
            )
            if trailer is not None
            else None
        ),
    )


async def read_cinema_page(
    view: CinemaView,
    *,
    country_code: str,
    language: Language,
    genre_ids: frozenset[int],
    offset: int,
    limit: int,
    origin: CinemaOrigin | None = None,
    now: datetime | None = None,
) -> CinemaPageResponse:
    """One page of a view of the country's cinema, with the view's exact total.

    Args:
        view: The view.
        country_code: A declared country.
        language: The person's language.
        genre_ids: TMDB genre ids (none: no filter).
        offset: The page's first film.
        limit: The page's size.
        origin: Where the films kept come from (none: no filter).
        now: The present (the country's date follows from it).

    Returns:
        The page, or the listing's unavailability stated with its reason.

    Raises:
        TmdbError: TMDB did not answer.
    """
    try:
        listing = await read_cinema_view(
            view,
            country_code=country_code,
            language=language,
            genre_ids=genre_ids,
            origin=origin,
            now=now,
        )
    except CinemaUnavailable as unavailable:
        return CinemaPageResponse(
            country=country_code,
            view=view,
            state=CinemaState.UNAVAILABLE,
            unavailable_reason=unavailable.reason,
            offset=offset,
            limit=limit,
            origin=origin,
        )
    return CinemaPageResponse(
        country=listing.country,
        view=view,
        state=CinemaState.READY,
        today=listing.today,
        week_start=listing.week_start,
        week_end=listing.week_end,
        items=[film_response(film) for film in listing.films[offset : offset + limit]],
        total=len(listing.films),
        offset=offset,
        limit=limit,
        complete=listing.complete,
        origin=origin,
        origin_unread=listing.origin_unread,
    )

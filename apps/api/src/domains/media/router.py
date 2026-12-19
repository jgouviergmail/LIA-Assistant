"""The Media API: the TV guide, the cinema, their images and a person's choices (lot C).

The reads ARE the ability: every route carries the operator's switch
(``PlatformCapability.MEDIA``) except reading one's own records — the choices and the
watch list, which then says nothing of where its films air (ADR-280);
every route is rate limited per account. No route holds a session across a wait
(ADR-304): each authenticates on a session of its own
(``get_current_active_session_for_stream``) and opens short ones for its reads — a guide
read on ONE snapshot (``guide_snapshot``). A read of a guide nobody built yet starts ONE
refresh after the answer, never one right after another (``note_guide_read``).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Annotated, NoReturn

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Query, Response
from pydantic import AwareDatetime

from src.core.config import settings
from src.core.constants import (
    MEDIA_CINEMA_OFFSET_MAX,
    MEDIA_CINEMA_PAGE_DEFAULT,
    MEDIA_CINEMA_PAGE_MAX,
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_IMAGE_CACHE_SECONDS,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TV_FILTER_VALUES_MAX,
    MEDIA_TV_GUIDE_CHANNELS_PAGE_DEFAULT,
    MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
    MEDIA_TV_GUIDE_OFFSET_MAX,
    MEDIA_TV_NAME_MAX_CHARS,
    MEDIA_TV_SEARCH_MAX_CHARS,
    MEDIA_WATCHLIST_MAX,
    MEDIA_WATCHLIST_PAGE_MAX,
    RATE_LIMIT_MEDIA_IMAGES_PER_MINUTE,
)
from src.core.exceptions import (
    raise_external_service_fetch_error,
    raise_not_found_or_unauthorized,
    raise_service_not_set_up,
    raise_unprocessable_entity,
)
from src.core.i18n import normalize_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.api_access import MEDIA_ABILITY, rate_limit_reads
from src.domains.media.cinema import FilmDetail
from src.domains.media.cinema_api import detail_response, film_response, read_cinema_page
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import (
    CinemaUnavailable,
    read_film_detail,
    read_genres,
    search_films,
)
from src.domains.media.countries import country
from src.domains.media.errors import raise_watchlist_full
from src.domains.media.images import (
    IMAGE_REFERENCE_MAX_CHARS,
    NOT_FOUND,
    REFUSED_REFERENCE,
    ImageRefused,
    read_media_image,
)
from src.domains.media.makers import read_work_makers
from src.domains.media.makers_api import WorkMakersResponse, makers_response
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import (
    effective_country,
    effective_views,
    load_preferences,
    prepare_stream_genres,
    read_preferences,
    update_preferences,
)
from src.domains.media.schemas import (
    CinemaFilmDetailResponse,
    CinemaGenreResponse,
    CinemaPageResponse,
    CinemaSearchResponse,
    FilmAiringsResponse,
    ImageVariant,
    MediaPreferencesResponse,
    MediaPreferencesUpdate,
    TvBroadcastDetailResponse,
    TvChannelsResponse,
    TvGuideResponse,
    WatchlistIdsResponse,
    WatchlistItemResponse,
    WatchlistResponse,
)
from src.domains.media.stream_router import router as stream_router
from src.domains.media.tv_airings import airings_of, film_airings
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_guide import (
    GuideQuery,
    guide_snapshot,
    read_broadcast,
    read_channels,
    read_guide,
)
from src.domains.media.tv_ingestion import note_guide_read, refresh_tv_source
from src.domains.media.tv_windows import TimeSlice, within_reach
from src.domains.media.usage_today import router as usage_router
from src.domains.media.views import CinemaView, TvView
from src.domains.media.watchlist import (
    WatchlistFull,
    drop_film,
    find_kept,
    item_response,
    keep_film,
    kept_ids,
    read_page,
    snapshot_of,
)
from src.domains.media.worklist_router import router as worklist_router
from src.domains.media.works import WorkKind, WorkRef
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter(prefix="/media", tags=["Media"])
router.include_router(stream_router)
router.include_router(worklist_router)
router.include_router(usage_router)

#: The operator's switch, on every route that IS the ability.
_ABILITY = MEDIA_ABILITY

CountryQuery = Annotated[
    str | None,
    Query(
        alias="country",
        pattern=r"^[A-Za-z]{2}$",
        description="A served country; the person's own when absent.",
    ),
]

rate_limit_images = create_user_rate_limiter(
    action="media_image",
    max_calls=RATE_LIMIT_MEDIA_IMAGES_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)
_READ = [*_ABILITY, Depends(rate_limit_reads)]
TmdbIdPath = Annotated[int, Path(ge=1, le=MEDIA_TMDB_ID_MAX, description="TMDB's id of the film.")]


async def _reader(user: User, asked: str | None) -> tuple[str, MediaPreferences | None]:
    """The country a read is for, and the person's choices (read once, on their own)."""
    async with get_db_context() as db:
        preferences = await load_preferences(db, user.id)
    code = asked.upper() if asked else effective_country(preferences, user.language)
    return code, preferences


def _within_reach(asked: datetime, *, what: str) -> None:
    """Refuse an instant the guide cannot hold (a 422, never an overflow's 500)."""
    if not within_reach(asked, datetime.now(UTC)):
        raise_unprocessable_entity(f"{what} is out of reach", field=what)


async def _note_read(code: str, background: BackgroundTasks) -> None:
    """Record the read; start ONE refresh when the source allows it (``refresh_wanted``)."""
    if country(code) is None:
        return
    if await note_guide_read(code):
        background.add_task(refresh_tv_source, code)


def _tmdb_failed(error: TmdbError) -> NoReturn:
    """A TMDB failure is an error, never « nothing showing »; its status is TMDB's own."""
    raise_external_service_fetch_error("tmdb", error.reason, error.status)


@router.get(
    "/tv/channels",
    response_model=TvChannelsResponse,
    summary="The channels of a country's guide",
    dependencies=_READ,
)
async def get_channels(
    background: BackgroundTasks,
    country_code: CountryQuery = None,
    user: User = Depends(get_current_active_session_for_stream),
) -> TvChannelsResponse:
    """Every channel of the guide, main ones first."""
    code, _preferences = await _reader(user, country_code)
    await _note_read(code, background)
    async with guide_snapshot() as db:
        return await read_channels(db, code)


@router.get(
    "/tv/guide",
    response_model=TvGuideResponse,
    summary="A view of a country's guide, paged by channel",
    dependencies=_READ,
)
async def get_guide(
    background: BackgroundTasks,
    country_code: CountryQuery = None,
    view: TvView | None = Query(
        default=None, description="The view; the person's default when absent."
    ),
    day: date | None = Query(default=None, description="The TV day (day, grid, prime, late)."),
    channels: list[str] = Query(
        default=[], max_length=MEDIA_TV_FILTER_VALUES_MAX, description="Source ids to keep."
    ),
    genres: list[TvGenre] = Query(default=[], description="Genres to keep."),
    slices: list[TimeSlice] = Query(default=[], description="Parts of the day to keep."),
    q: str | None = Query(
        default=None, max_length=MEDIA_TV_SEARCH_MAX_CHARS, description="Search."
    ),
    offset: int = Query(
        default=0, ge=0, le=MEDIA_TV_GUIDE_OFFSET_MAX, description="The page's first channel."
    ),
    limit: int = Query(
        default=MEDIA_TV_GUIDE_CHANNELS_PAGE_DEFAULT,
        ge=1,
        le=MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
        description="How many channels per page.",
    ),
    user: User = Depends(get_current_active_session_for_stream),
) -> TvGuideResponse:
    """One view of the guide; ``state`` says when it is still being prepared.

    Raises:
        UnprocessableEntityError: The day is out of the guide's reach.
    """
    if day is not None:
        _within_reach(datetime.combine(day, time(0), UTC), what="day")
    code, preferences = await _reader(user, country_code)
    await _note_read(code, background)
    query = GuideQuery(
        country=code,
        view=view or effective_views(preferences)[0],
        day=day,
        channels=frozenset(channels),
        genres=frozenset(genres),
        slices=frozenset(slices),
        search=q,
        offset=offset,
        limit=limit,
    )
    async with guide_snapshot() as db:
        return await read_guide(db, query, now=datetime.now(UTC))


@router.get(
    "/tv/broadcast",
    response_model=TvBroadcastDetailResponse,
    summary="One broadcast, whole",
    dependencies=_READ,
)
async def get_broadcast(
    channel: str = Query(
        max_length=MEDIA_TV_NAME_MAX_CHARS, description="The channel's source id."
    ),
    start: AwareDatetime = Query(description="When the broadcast starts, with its offset."),
    country_code: CountryQuery = None,
    user: User = Depends(get_current_active_session_for_stream),
) -> TvBroadcastDetailResponse:
    """A broadcast named by its channel and its start (stable across refreshes).

    Raises:
        UnprocessableEntityError: The start is out of the guide's reach.
        NotFoundError: The active guide has no such broadcast.
    """
    _within_reach(start, what="start")
    code, _preferences = await _reader(user, country_code)
    async with guide_snapshot() as db:
        found = await read_broadcast(db, code, channel, start)
    if found is None:
        raise_not_found_or_unauthorized("tv_broadcast")
    return found


@router.get(
    "/cinema",
    response_model=CinemaPageResponse,
    summary="A view of a country's cinema",
    dependencies=_READ,
)
async def get_cinema(
    country_code: CountryQuery = None,
    view: CinemaView | None = Query(default=None, description="The view; the person's default."),
    genres: list[int] = Query(
        default=[], max_length=MEDIA_TV_FILTER_VALUES_MAX, description="TMDB genre ids to keep."
    ),
    origin: CinemaOrigin | None = Query(
        default=None,
        description="Where the films kept come from: a country, or a part of the world.",
    ),
    offset: int = Query(
        default=0, ge=0, le=MEDIA_CINEMA_OFFSET_MAX, description="The page's first film."
    ),
    limit: int = Query(
        default=MEDIA_CINEMA_PAGE_DEFAULT,
        ge=1,
        le=MEDIA_CINEMA_PAGE_MAX,
        description="How many films per page.",
    ),
    user: User = Depends(get_current_active_session_for_stream),
) -> CinemaPageResponse:
    """The view's films; ``state`` says when the cinema is not set up here.

    Raises:
        NotFoundError: The country is not served.
        ExternalServiceError: TMDB did not answer.
    """
    code, preferences = await _reader(user, country_code)
    if country(code) is None:
        raise_not_found_or_unauthorized("media_country")
    try:
        return await read_cinema_page(
            view or effective_views(preferences)[1],
            country_code=code,
            language=normalize_language(user.language),
            genre_ids=frozenset(genres),
            origin=origin,
            offset=offset,
            limit=limit,
        )
    except TmdbError as error:
        _tmdb_failed(error)


@router.get(
    "/cinema/search",
    response_model=CinemaSearchResponse,
    summary="Search movie titles, including films outside the theatrical selection",
    dependencies=_READ,
)
async def search_cinema(
    q: str = Query(min_length=1, max_length=MEDIA_FILM_SEARCH_MAX_CHARS, pattern=r"\S"),
    country_code: CountryQuery = None,
    user: User = Depends(get_current_active_session_for_stream),
) -> CinemaSearchResponse:
    """Read the existing cached title-search door after releasing the preferences session.

    Raises:
        NotFoundError: The requested country is unsupported.
        ExternalServiceError: The provider is unavailable or not configured.
    """
    code, _ = await _reader(user, country_code)
    if country(code) is None:
        raise_not_found_or_unauthorized("media_country")
    try:
        found = await search_films(
            q.strip(), country_code=code, language=normalize_language(user.language)
        )
    except CinemaUnavailable as unavailable:
        raise_service_not_set_up("tmdb", unavailable.reason)
    except TmdbError as error:
        _tmdb_failed(error)
    return CinemaSearchResponse(
        country=code,
        items=[film_response(film) for film in found.films],
        total=found.total,
        truncated=found.total > len(found.films),
    )


@router.get(
    "/cinema/films/{tmdb_id}",
    response_model=CinemaFilmDetailResponse,
    summary="One film, whole",
    dependencies=_READ,
)
async def get_film(
    tmdb_id: TmdbIdPath,
    country_code: CountryQuery = None,
    user: User = Depends(get_current_active_session_for_stream),
) -> CinemaFilmDetailResponse:
    """The film's page.

    Raises:
        NotFoundError: TMDB knows no such film, or the country is not served.
        ExternalServiceError: The cinema is not set up here, or TMDB did not answer.
    """
    code, _preferences = await _reader(user, country_code)
    return detail_response(await _read_detail(tmdb_id, code, user))


async def _read_detail(tmdb_id: int, code: str, user: User) -> FilmDetail:
    """One film from TMDB (its cached door), or the refusal of the route that reads it."""
    if country(code) is None:
        raise_not_found_or_unauthorized("media_country")
    try:
        detail = await read_film_detail(
            tmdb_id, country_code=code, language=normalize_language(user.language)
        )
    except CinemaUnavailable as unavailable:
        raise_service_not_set_up("tmdb", unavailable.reason)
    except TmdbError as error:
        _tmdb_failed(error)
    if detail is None:
        raise_not_found_or_unauthorized("film")
    return detail


@router.get(
    "/cinema/films/{tmdb_id}/airings",
    response_model=FilmAiringsResponse,
    summary="Where to see a film on TV",
    dependencies=_READ,
)
async def get_film_airings(
    tmdb_id: TmdbIdPath,
    country_code: CountryQuery = None,
    user: User = Depends(get_current_active_session_for_stream),
) -> FilmAiringsResponse:
    """The film's upcoming broadcasts in the country's guide, the first ones and how many.

    Raises:
        NotFoundError: The country is not served.
    """
    code, _preferences = await _reader(user, country_code)
    place = country(code)
    if place is None:
        raise_not_found_or_unauthorized("media_country")
    read = await airings_of(code, [tmdb_id])
    found = film_airings(read, tmdb_id)
    return FilmAiringsResponse(
        tmdb_id=tmdb_id,
        country=code,
        zone=place.zone,
        airings=found.airings if found else [],
        total=found.total if found else None,
        covered_until=read.covered_until if read else None,
    )


@router.get(
    "/works/{kind}/{tmdb_id}/makers",
    response_model=WorkMakersResponse,
    summary="Who made a work, and the works they made",
    dependencies=_READ,
)
async def get_work_makers(
    kind: WorkKind,
    tmdb_id: TmdbIdPath,
    country_code: CountryQuery = None,
    user: User = Depends(get_current_active_session_for_stream),
) -> WorkMakersResponse:
    """« Films of the director »: a film's directors, a series' creators, and their works.

    No model and nothing recorded (ADR-401 amendment 2026-12-17): the work's sheet, then each
    maker's page, from the section's cache when warm.

    Raises:
        NotFoundError: The country is not served, or TMDB knows no such work.
        ExternalServiceError: The cinema is not set up here, or TMDB did not read the work.
    """
    code, _preferences = await _reader(user, country_code)
    if country(code) is None:
        raise_not_found_or_unauthorized("media_country")
    try:
        found = await read_work_makers(
            WorkRef(kind=kind, tmdb_id=tmdb_id),
            country=code,
            language=normalize_language(user.language),
            limit=settings.media_maker_works_max,
        )
    except CinemaUnavailable as unavailable:
        raise_service_not_set_up("tmdb", unavailable.reason)
    except TmdbError as error:
        _tmdb_failed(error)
    if found is None:
        raise_not_found_or_unauthorized("media_work")
    return makers_response(found)


@router.get(
    "/cinema/genres",
    response_model=list[CinemaGenreResponse],
    summary="TMDB's film genres, in the person's language",
    dependencies=_READ,
)
async def get_genres(
    user: User = Depends(get_current_active_session_for_stream),
) -> list[CinemaGenreResponse]:
    """The genres a cinema view filters on.

    Raises:
        BaseAPIException: 503 coded ``service_not_set_up`` when the cinema is not set up here,
            a plain 503 when TMDB did not answer.
    """
    try:
        genres = await read_genres(normalize_language(user.language))
    except CinemaUnavailable as unavailable:
        raise_service_not_set_up("tmdb", unavailable.reason)
    except TmdbError as error:
        _tmdb_failed(error)
    return [CinemaGenreResponse(id=genre.id, name=genre.name) for genre in genres]


@router.get(
    "/images/{reference}",
    summary="An image of the guide or the cinema, through the proxy",
    response_class=Response,
    dependencies=[*_ABILITY, Depends(rate_limit_images)],
)
async def get_image(
    reference: str = Path(
        max_length=IMAGE_REFERENCE_MAX_CHARS, description="A reference this server issued."
    ),
    variant: ImageVariant | None = Query(
        default=None,
        description="The frame the picture is drawn for; absent, the image as its host serves it.",
    ),
    _user: User = Depends(get_current_active_session_for_stream),
) -> Response:
    """The image's bytes, typed by what they are, cached privately.

    A named frame gets the picture composed for it: a still or a poster whole in a row or
    a hero, a logo at its size, far lighter than the source.

    Raises:
        NotFoundError: The reference names nothing this server issued, or the image is gone.
        ExternalServiceError: The image could not be fetched.
    """
    try:
        image = await read_media_image(reference, variant)
    except ImageRefused as refused:
        if refused.reason in (REFUSED_REFERENCE, NOT_FOUND):
            raise_not_found_or_unauthorized("media_image")
        raise_external_service_fetch_error("media_image", refused.reason)
    return Response(
        content=image.content,
        media_type=image.content_type,
        headers={
            "Cache-Control": f"private, max-age={MEDIA_IMAGE_CACHE_SECONDS}",
            # The precedent of the profile image proxy: the page is cross-origin isolated.
            "Cross-Origin-Resource-Policy": "cross-origin",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/preferences",
    response_model=MediaPreferencesResponse,
    summary="The person's Media choices",
    dependencies=[Depends(rate_limit_reads)],
)
async def get_preferences(
    user: User = Depends(get_current_active_session_for_stream),
) -> MediaPreferencesResponse:
    """The choices and what they resolve to (the record: readable whatever the switch)."""
    async with get_db_context() as db:
        return await read_preferences(db, user.id, user.language)


@router.patch(
    "/preferences",
    response_model=MediaPreferencesResponse,
    summary="Change the person's Media choices",
    dependencies=[*_ABILITY, Depends(rate_limit_reads)],
)
async def patch_preferences(
    change: MediaPreferencesUpdate,
    user: User = Depends(get_current_active_session_for_stream),
) -> MediaPreferencesResponse:
    """Change what the request carries; ``country: null`` follows the language again."""
    try:
        known_genres = await prepare_stream_genres(change, normalize_language(user.language))
    except CinemaUnavailable as unavailable:
        raise_service_not_set_up("tmdb", unavailable.reason)
    except TmdbError as error:
        _tmdb_failed(error)
    async with get_db_context() as db:
        return await update_preferences(
            db, user.id, user.language, change, known_stream_genres=known_genres
        )


@router.get(
    "/watchlist",
    response_model=WatchlistResponse,
    summary="The films the person keeps to watch",
    dependencies=[Depends(rate_limit_reads)],
)
async def get_watchlist(
    # Bounded by what a list can hold: past it, a 422 (never an INTEGER overflow's 500).
    offset: int = Query(
        default=0, ge=0, le=MEDIA_WATCHLIST_MAX, description="The page's first film."
    ),
    limit: int = Query(
        default=MEDIA_WATCHLIST_PAGE_MAX, ge=1, le=MEDIA_WATCHLIST_PAGE_MAX, description="Size."
    ),
    user: User = Depends(get_current_active_session_for_stream),
) -> WatchlistResponse:
    """A page of Cinema records, readable without a provider or the TV guide."""
    code, _preferences = await _reader(user, None)
    async with get_db_context() as db:
        rows, total = await read_page(db, user.id, offset=offset, limit=limit)
    return WatchlistResponse(
        items=[item_response(row) for row in rows],
        total=total,
        offset=offset,
        limit=limit,
        country=code,
    )


@router.get(
    "/watchlist/ids",
    response_model=WatchlistIdsResponse,
    summary="Every film the person keeps (their TMDB ids)",
    dependencies=[Depends(rate_limit_reads)],
)
async def get_watchlist_ids(
    user: User = Depends(get_current_active_session_for_stream),
) -> WatchlistIdsResponse:
    """The films kept, newest first: what a page of films marks as kept."""
    async with get_db_context() as db:
        return WatchlistIdsResponse(tmdb_ids=await kept_ids(db, user.id))


@router.put(
    "/watchlist/{tmdb_id}",
    response_model=WatchlistItemResponse,
    summary="Keep a film to watch",
    dependencies=[*_ABILITY, Depends(rate_limit_reads)],
)
async def put_watchlist_film(
    tmdb_id: TmdbIdPath,
    user: User = Depends(get_current_active_session_for_stream),
) -> WatchlistItemResponse:
    """Keep a film (a film already kept answers its row): its snapshot is read from TMDB.

    Raises:
        NotFoundError: TMDB knows no such film.
        ExternalServiceError: The cinema is not set up here, or TMDB did not answer.
        WatchlistFullError: The list holds its ceiling (409).
    """
    async with get_db_context() as db:
        existing = await find_kept(db, user.id, tmdb_id)
    if existing is not None:
        return item_response(existing)
    code, _preferences = await _reader(user, None)
    # TMDB is read with no session open (ADR-304); the keep then holds the account's lock.
    detail = await _read_detail(tmdb_id, code, user)
    async with get_db_context() as db:
        try:
            item = await keep_film(db, user.id, snapshot_of(detail.film))
        except WatchlistFull:
            raise_watchlist_full(MEDIA_WATCHLIST_MAX, user.language)
        return item_response(item)


@router.delete(
    "/watchlist/{tmdb_id}",
    status_code=204,
    summary="Take a film out of the list",
    dependencies=[*_ABILITY, Depends(rate_limit_reads)],
)
async def delete_watchlist_film(
    tmdb_id: TmdbIdPath,
    user: User = Depends(get_current_active_session_for_stream),
) -> Response:
    """Take it out (a film the list does not hold is no error)."""
    async with get_db_context() as db:
        await drop_film(db, user.id, tmdb_id)
    return Response(status_code=204)

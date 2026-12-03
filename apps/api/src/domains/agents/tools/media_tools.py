"""LangChain tools of the Media section (lot F, 2026-11-27).

Two agents, five read tools:

- ``broadcast_agent``: :func:`get_tv_guide_tool` (a view of a country's guide) and
  :func:`get_tv_broadcast_tool` (one broadcast whole);
- ``film_agent``: :func:`list_cinema_films_tool` (the cinema's views),
  :func:`search_films_tool` (a title at TMDB) and :func:`get_film_details_tool`.

They read through the doors the page reads through (``tv_guide``, ``cinema_service``,
``preferences``): the person's country is their choice, else their language's, and a
country asked for is one the section serves or the call is refused; a read of a guide
is recorded and starts the refresh it is owed, as on the page.

A source says why it has nothing — a guide being prepared, a country no source serves,
a guide that gives no genres, a day it does not cover, TMDB not set up or refusing the
instance's key — and is never answered as an empty list. A cut is stated: the guide
keeps whole channels in its own order (main ones first) up to the bound and says how
many it showed of how many; a total is exact or absent (ADR-185). A refusal states the
rule it applies, never the value it could not read (ADR-184, ADR-318).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_BROADCASTS_MAX,
    MEDIA_TOOL_FILM_SEARCH_DEFAULT,
    MEDIA_TOOL_FILM_SEARCH_MAX,
    MEDIA_TOOL_FILMS_DEFAULT,
    MEDIA_TOOL_FILMS_MAX,
    MEDIA_TOOL_NAME_MAX_CHARS,
    MEDIA_TV_FILTER_VALUES_MAX,
    MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
    MEDIA_TV_SEARCH_MAX_CHARS,
)
from src.core.i18n_types import Language
from src.domains.agents.constants import (
    AGENT_BROADCAST,
    AGENT_FILM,
    CONTEXT_DOMAIN_BROADCASTS,
    CONTEXT_DOMAIN_FILMS,
)
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.media.payloads import (
    airing_payload,
    airings_note,
    broadcast_item,
    broadcast_payload,
    film_detail_payload,
    film_item,
    film_payload,
    following_payload,
    guide_until,
    name_key,
    resolve_channels,
)
from src.domains.agents.media.tool_support import (
    asked_country,
    cinema_failure,
    film_offers,
    rejected_input,
    run_language,
)
from src.domains.agents.media.wordings import (
    BROADCAST_CHANNEL_DESCRIPTION,
    BROADCAST_START_DESCRIPTION,
    CHANNELS_DESCRIPTION,
    CINEMA_VIEW_DESCRIPTION,
    COUNTRY_DESCRIPTION,
    FILM_GENRES_DESCRIPTION,
    FILM_ORIGIN_DESCRIPTION,
    FILM_QUERY_DESCRIPTION,
    FILMS_LIMIT_DESCRIPTION,
    MOMENTS_DESCRIPTION,
    SEARCH_LIMIT_DESCRIPTION,
    TMDB_ID_DESCRIPTION,
    TV_DAY_DESCRIPTION,
    TV_GENRES_DESCRIPTION,
    TV_QUERY_DESCRIPTION,
    TV_VIEW_DESCRIPTION,
)
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import (
    handle_tool_exception,
    parse_user_id,
    validate_runtime_config,
)
from src.domains.media.cinema_api import detail_response, film_response, read_cinema_page
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import (
    CinemaUnavailable,
    read_film_detail,
    read_genres,
    search_films,
)
from src.domains.media.countries import country as served_country
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import effective_country, effective_views, load_preferences
from src.domains.media.schemas import (
    CinemaPageResponse,
    CinemaState,
    GuideState,
    SourceAttribution,
    TvBroadcastDetailResponse,
    TvChannelScheduleResponse,
    TvGuideResponse,
)
from src.domains.media.stream_offers import peek_availability
from src.domains.media.tv_airings import airings_of, film_airings
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_guide import GuideQuery, guide_snapshot, read_channels, read_guide
from src.domains.media.tv_guide import read_broadcast as read_one_broadcast
from src.domains.media.tv_ingestion import note_guide_read, refresh_tv_source
from src.domains.media.tv_sources import tv_source
from src.domains.media.tv_windows import TimeSlice, reachable_days
from src.domains.media.views import CinemaView, TvView
from src.domains.media.works import WorkRef
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.database.session import get_db_context

_RuntimeArg = Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg]


# --- the person -----------------------------------------------------------------------


async def _person_country(
    user_id: UUID, asked: str | None, language: Language
) -> tuple[str, MediaPreferences | None] | UnifiedToolOutput:
    """The country a read is for, and the person's choices (on a session of their own).

    A country asked for is one the section serves, or the call is refused naming those
    it serves: « UK » or « France » never reaches a guide under another code.
    """
    code = asked_country(asked)
    if isinstance(code, UnifiedToolOutput):
        return code
    async with get_db_context() as db:
        preferences = await load_preferences(db, user_id)
    return code or effective_country(preferences, language), preferences


async def _note_read(code: str) -> None:
    """Record the read; start ONE refresh when the source allows it (as the page does)."""
    if served_country(code) is not None and await note_guide_read(code):
        safe_fire_and_forget(refresh_tv_source(code))


def _clamped(limit: int | None, default: int, maximum: int) -> int:
    """A limit within its bounds: a number out of them is repaired, never refused (ADR-184)."""
    return min(max(limit if limit is not None else default, 1), maximum)


def _names_refusal(names: list[str] | None, what: str) -> UnifiedToolOutput | None:
    """The published bounds of a list of names (channels, genres), enforced."""
    if names is None:
        return None
    if len(names) > MEDIA_TV_FILTER_VALUES_MAX:
        return rejected_input(f"At most {MEDIA_TV_FILTER_VALUES_MAX} {what}.")
    if any(len(name) > MEDIA_TOOL_NAME_MAX_CHARS for name in names):
        return rejected_input(
            f"A name of the {what} holds at most {MEDIA_TOOL_NAME_MAX_CHARS} characters."
        )
    return None


# --- the guide --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _GuideAsk:
    """What a guide call asks for, its values already checked."""

    view: TvView | None
    day: date | None
    channels: tuple[str, ...]
    genres: tuple[TvGenre, ...]
    moments: tuple[TimeSlice, ...]
    query: str | None


def _read_day(day: str | None) -> date | None | UnifiedToolOutput:
    """The day asked, within the reach the route applies (``tv_windows``'s one rule)."""
    if day is None:
        return None
    first, last = reachable_days(datetime.now(UTC))
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        # The refusal states the format and the reach, never the value it could not read.
        return rejected_input(f"day is not a date: give it as YYYY-MM-DD, from {first} to {last}.")
    if not first <= parsed <= last:
        return rejected_input(f"day is out of the guide's reach: from {first} to {last}.")
    return parsed


def _guide_input_refusal(channels: list[str] | None, query: str | None) -> UnifiedToolOutput | None:
    refusal = _names_refusal(channels, "channels")
    if refusal is not None:
        return refusal
    if query is not None and len(query) > MEDIA_TV_SEARCH_MAX_CHARS:
        return rejected_input(f"A search holds at most {MEDIA_TV_SEARCH_MAX_CHARS} characters.")
    return None


def _schedule_payloads(
    schedule: TvChannelScheduleResponse, guide: TvGuideResponse, now: datetime
) -> list[dict[str, Any]]:
    zone = ZoneInfo(guide.zone) if guide.zone else None
    payloads = [
        broadcast_payload(
            broadcast,
            channel=schedule.channel.name,
            zone=zone,
            now=now,
            source=guide.source,
            country=guide.country,
        )
        for broadcast in schedule.broadcasts
    ]
    if payloads and schedule.following is not None:
        # The live view says what follows (the page's « Then at … »).
        payloads[-1]["then"] = following_payload(schedule.following, zone)
    return payloads


def _kept_broadcasts(
    guide: TvGuideResponse, now: datetime
) -> tuple[list[dict[str, Any]], int, int]:
    """Whole channels in the guide's order while the bound holds.

    A channel is never cut in its middle, except the first when it alone exceeds the
    bound; the next channel that does not fit ends the answer, so the main channels
    are the ones shown.

    Returns:
        ``(kept, channels shown, broadcasts in the page read)``.
    """
    kept: list[dict[str, Any]] = []
    shown = every = 0
    full = False
    for schedule in guide.channels:
        count = len(schedule.broadcasts)
        every += count
        if full or not count:
            continue
        room = MEDIA_TOOL_BROADCASTS_MAX - len(kept)
        if count > room and kept:
            full = True
            continue
        kept.extend(_schedule_payloads(schedule, guide, now)[:room])
        shown += 1
        full = len(kept) >= MEDIA_TOOL_BROADCASTS_MAX
    return kept, shown, every


def _guide_refusal(guide: TvGuideResponse, ask: _GuideAsk) -> UnifiedToolOutput | None:
    """What a ready guide cannot answer, said instead of an empty list (ADR-292)."""
    if guide.state is not GuideState.READY:
        return None
    if ask.genres and not guide.genres_available:
        return rejected_input(
            "This guide gives no genres: read it without `genres` (words of a title go in "
            "`query`)."
        )
    if ask.day is not None and ask.day not in guide.days:
        if not any(schedule.broadcasts for schedule in guide.channels):
            if not guide.days:
                return rejected_input(
                    "The guide holds no day from today on yet.", ToolErrorCode.NOT_FOUND
                )
            return rejected_input(
                f"The guide covers {guide.days[0]} to {guide.days[-1]}: ask for one of these days."
            )
    return None


def _guide_header(
    guide: TvGuideResponse, count: int, shown: int, truncated: bool, unknown: list[str]
) -> str:
    message = (
        f"{count} broadcasts on {shown} channels ({guide.view.value}, {guide.day.isoformat()}, "
        f"times on the guide's clock in {guide.zone})."
    )
    if truncated:
        message += (
            f" Cut: {shown} of {guide.total_channels} channels shown, main ones first; name "
            "channels, keep parts of the day (`moments`) or a narrower view to read others."
        )
    if unknown:
        # The names travel in the data block (`unknown_channels`); the header counts them.
        message += f" {len(unknown)} of the channels asked are not in this guide."
    return message


def _guide_answer(
    guide: TvGuideResponse, unknown: list[str], now: datetime, tool_name: str
) -> UnifiedToolOutput:
    kept, shown, every = _kept_broadcasts(guide, now)
    # Exact only when every channel of the view was read; else the total is unknown.
    whole = guide.total_channels <= len(guide.channels)
    truncated = len(kept) < every or not whole
    structured = {
        "broadcasts": kept,
        "channels_shown": shown,
        "channels_total": guide.total_channels,
        "broadcasts_total": every if whole else None,
        "truncated": truncated,
        "state": guide.state.value,
        "country": guide.country,
        "zone": guide.zone,
        "view": guide.view.value,
        "day": guide.day.isoformat(),
        "days": [day.isoformat() for day in guide.days],
        "genres_available": guide.genres_available,
        "unknown_channels": unknown,
    }
    if guide.state is not GuideState.READY:
        message = (
            f"The TV guide of {guide.country} is being prepared: it will be readable shortly."
            if guide.state is GuideState.PREPARING
            else f"No TV guide source serves {guide.country}."
        )
        return UnifiedToolOutput.data_success(message=message, structured_data=structured)
    return UnifiedToolOutput.data_success(
        message=_guide_header(guide, len(kept), shown, truncated, unknown),
        registry_updates={item["id"]: broadcast_item(item, tool_name) for item in kept},
        structured_data=structured,
    )


async def _read_guide_answer(
    code: str, preferences: MediaPreferences | None, ask: _GuideAsk
) -> UnifiedToolOutput:
    async with guide_snapshot() as db:
        listed = await read_channels(db, code)
        source_ids, unknown = resolve_channels(ask.channels, listed.channels)
        # Names are judged on a READY guide only: one being prepared answers its state.
        if ask.channels and not source_ids and listed.state is GuideState.READY:
            return rejected_input(
                "None of the channels asked is in this guide: read it without `channels` "
                "to see the names it carries.",
                ToolErrorCode.NOT_FOUND,
            )
        guide = await read_guide(
            db,
            GuideQuery(
                country=code,
                view=ask.view or effective_views(preferences)[0],
                day=ask.day,
                channels=frozenset(source_ids),
                genres=frozenset(ask.genres),
                slices=frozenset(ask.moments),
                search=ask.query,
                offset=0,
                limit=MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
            ),
            now=datetime.now(UTC),
        )
    refusal = _guide_refusal(guide, ask)
    return refusal or _guide_answer(guide, unknown, datetime.now(UTC), "get_tv_guide_tool")


@connector_tool(
    name="get_tv_guide",
    agent_name=AGENT_BROADCAST,
    context_domain=CONTEXT_DOMAIN_BROADCASTS,
    category="read",
)
async def get_tv_guide_tool(
    view: Annotated[TvView | None, TV_VIEW_DESCRIPTION] = None,
    day: Annotated[str | None, TV_DAY_DESCRIPTION] = None,
    channels: Annotated[list[str] | None, CHANNELS_DESCRIPTION] = None,
    genres: Annotated[list[TvGenre] | None, TV_GENRES_DESCRIPTION] = None,
    moments: Annotated[list[TimeSlice] | None, MOMENTS_DESCRIPTION] = None,
    query: Annotated[str | None, TV_QUERY_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Read the TV guide of a country: a view, a day, channels, genres, moments, words.

    Returns the broadcasts on the guide's own clock (``start_local``, its zone in
    ``zone``), main channels first; a guide being prepared, a country no source serves,
    a guide giving no genres and a day it does not cover are said.
    """
    config = validate_runtime_config(runtime, "get_tv_guide_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    refusal = _guide_input_refusal(channels, query)
    if refusal is not None:
        return refusal
    parsed_day = _read_day(day)
    if isinstance(parsed_day, UnifiedToolOutput):
        return parsed_day
    ask = _GuideAsk(
        view=view,
        day=parsed_day,
        channels=tuple(channels or ()),
        genres=tuple(genres or ()),
        moments=tuple(moments or ()),
        query=query.strip() if query and query.strip() else None,
    )
    try:
        place = await _person_country(parse_user_id(config.user_id), country, run_language(runtime))
        if isinstance(place, UnifiedToolOutput):
            return place
        code, preferences = place
        await _note_read(code)
        return await _read_guide_answer(code, preferences, ask)
    except Exception as exc:
        return handle_tool_exception(exc, "get_tv_guide_tool", {"view": view, "day": day})


def _broadcast_answer(found: TvBroadcastDetailResponse, code: str) -> UnifiedToolOutput:
    place, publisher = served_country(code), tv_source(code)
    payload = {
        **broadcast_payload(
            found.broadcast,
            channel=found.channel.name,
            zone=ZoneInfo(place.zone) if place else None,
            now=datetime.now(UTC),
            source=(
                SourceAttribution(name=publisher.attribution_name, url=publisher.attribution_url)
                if publisher
                else None
            ),
            country=code,
        ),
        "description": found.description,
        "credits": found.credits,
    }
    return UnifiedToolOutput.data_success(
        # The guide's words are data: the header names none of them (ADR-347).
        message="One broadcast read whole.",
        registry_updates={payload["id"]: broadcast_item(payload, "get_tv_broadcast_tool")},
        structured_data={"broadcast": payload},
    )


def _read_instant(start_at: str) -> datetime | UnifiedToolOutput:
    try:
        start = datetime.fromisoformat(start_at)
    except ValueError:
        start = None
    if start is None or start.tzinfo is None:
        return rejected_input(
            "start_at is not an instant with its offset: give the `start_at` a guide answer "
            "returned (e.g. 2026-11-26T20:10:00+00:00)."
        )
    return start


@connector_tool(
    name="get_tv_broadcast",
    agent_name=AGENT_BROADCAST,
    context_domain=CONTEXT_DOMAIN_BROADCASTS,
    # One broadcast in focus: the guide's list the person reads from stays whole.
    context_save_mode=ContextSaveMode.CURRENT,
    category="read",
)
async def get_tv_broadcast_tool(
    channel_id: Annotated[str, BROADCAST_CHANNEL_DESCRIPTION],
    start_at: Annotated[str, BROADCAST_START_DESCRIPTION],
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Read one broadcast whole: its full description and its credits."""
    config = validate_runtime_config(runtime, "get_tv_broadcast_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    start = _read_instant(start_at)
    if isinstance(start, UnifiedToolOutput):
        return start
    try:
        place = await _person_country(parse_user_id(config.user_id), country, run_language(runtime))
        if isinstance(place, UnifiedToolOutput):
            return place
        code, _preferences = place
        async with guide_snapshot() as db:
            found = await read_one_broadcast(db, code, channel_id, start)
        if found is None:
            return rejected_input(
                "No such broadcast in that country's guide (pass the broadcast's `country`).",
                ToolErrorCode.NOT_FOUND,
            )
        return _broadcast_answer(found, code)
    except Exception as exc:
        return handle_tool_exception(exc, "get_tv_broadcast_tool", {"channel_id": channel_id})


# --- the cinema -------------------------------------------------------------------------


def _films_answer(
    films: list[dict[str, Any]],
    total: int | None,
    tool_name: str,
    extra: dict[str, Any],
    note: str = "",
) -> UnifiedToolOutput:
    header = (
        f"{len(films)} films of {total}."
        if total is not None
        else f"{len(films)} films; TMDB's lists were read in part, so their total is unknown."
    )
    return UnifiedToolOutput.data_success(
        message=header + note,
        registry_updates={film["id"]: film_item(film, tool_name) for film in films},
        structured_data={
            "films": films,
            "total": total,
            "truncated": total is None or len(films) < total,
            **extra,
        },
    )


async def _genre_ids(
    names: list[str], language: Language
) -> tuple[list[int], list[str], list[str]]:
    """The TMDB ids of the genres named (by ``name_key``), the names none matches, TMDB's names."""
    genres = await read_genres(language)
    known = {name_key(genre.name): genre.id for genre in genres}
    ids = list(dict.fromkeys(known[name_key(name)] for name in names if name_key(name) in known))
    unknown = [name for name in names if name_key(name) not in known]
    return ids, unknown, [genre.name for genre in genres]


def _cinema_answer(page: CinemaPageResponse, unknown: list[str]) -> UnifiedToolOutput:
    """A page of a view; a listing TMDB served in part has no exact total (ADR-185)."""
    extra = {
        "view": page.view.value,
        "week_start": page.week_start.isoformat() if page.week_start else None,
        "week_end": page.week_end.isoformat() if page.week_end else None,
        "listing_complete": page.complete,
        "unknown_genres": unknown,
        "origin": page.origin.value if page.origin else None,
        "origin_unread": page.origin_unread,
    }
    note = f" {len(unknown)} of the genres asked are not TMDB genres." if unknown else ""
    if page.origin_unread:
        # Said, never read as « not from there » (ADR-303): the films nobody could place.
        note += (
            f" The origin of {page.origin_unread} films could not be read: they are left "
            "out of this cut."
        )
    films = [film_payload(film) for film in page.items]
    total = page.total if page.complete else None
    return _films_answer(films, total, "list_cinema_films_tool", extra, note)


@connector_tool(
    name="list_cinema_films",
    agent_name=AGENT_FILM,
    context_domain=CONTEXT_DOMAIN_FILMS,
    category="read",
)
async def list_cinema_films_tool(
    view: Annotated[CinemaView | None, CINEMA_VIEW_DESCRIPTION] = None,
    genres: Annotated[list[str] | None, FILM_GENRES_DESCRIPTION] = None,
    origin: Annotated[CinemaOrigin | None, FILM_ORIGIN_DESCRIPTION] = None,
    limit: Annotated[int | None, FILMS_LIMIT_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """List the films at the cinema in a country, by view, genre and origin."""
    config = validate_runtime_config(runtime, "list_cinema_films_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    refusal = _names_refusal(genres, "genres")
    if refusal is not None:
        return refusal
    language = run_language(runtime)
    try:
        place = await _person_country(parse_user_id(config.user_id), country, language)
        if isinstance(place, UnifiedToolOutput):
            return place
        code, preferences = place
        ids: list[int] = []
        unknown: list[str] = []
        if genres:
            # Read only when asked: a genre list TMDB cannot serve fails no plain listing.
            ids, unknown, catalogue = await _genre_ids(genres, language)
            if not ids:
                return rejected_input(
                    f"None of the genres asked is a TMDB genre. TMDB's genres: "
                    f"{', '.join(catalogue)}.",
                    ToolErrorCode.NOT_FOUND,
                )
        page = await read_cinema_page(
            view or effective_views(preferences)[1],
            country_code=code,
            language=language,
            genre_ids=frozenset(ids),
            origin=origin,
            offset=0,
            limit=_clamped(limit, MEDIA_TOOL_FILMS_DEFAULT, MEDIA_TOOL_FILMS_MAX),
        )
    except Exception as exc:
        return cinema_failure(exc, "list_cinema_films_tool")
    if page.state is not CinemaState.READY:
        # The page's read states an instance with no TMDB rather than raising it.
        return cinema_failure(
            CinemaUnavailable(page.unavailable_reason or "unavailable"), "list_cinema_films_tool"
        )
    return _cinema_answer(page, unknown)


@connector_tool(
    name="search_films",
    agent_name=AGENT_FILM,
    context_domain=CONTEXT_DOMAIN_FILMS,
    category="read",
)
async def search_films_tool(
    query: Annotated[str, FILM_QUERY_DESCRIPTION],
    limit: Annotated[int | None, SEARCH_LIMIT_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Search films at TMDB by title, most relevant first."""
    config = validate_runtime_config(runtime, "search_films_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    if not query.strip() or len(query) > MEDIA_FILM_SEARCH_MAX_CHARS:
        return rejected_input(f"A title of 1 to {MEDIA_FILM_SEARCH_MAX_CHARS} characters.")
    language = run_language(runtime)
    try:
        place = await _person_country(parse_user_id(config.user_id), country, language)
        if isinstance(place, UnifiedToolOutput):
            return place
        code, _preferences = place
        found = await search_films(query, country_code=code, language=language)
    except Exception as exc:
        return cinema_failure(exc, "search_films_tool")
    kept = found.films[
        : _clamped(limit, MEDIA_TOOL_FILM_SEARCH_DEFAULT, MEDIA_TOOL_FILM_SEARCH_MAX)
    ]
    films = []
    for film in kept:
        # A title result causes no per-item provider fan-out. The detail door can refresh
        # an absent offer; an already fresh observation retains its original deadline.
        offers = await peek_availability(WorkRef(kind="movie", tmdb_id=film.tmdb_id), country=code)
        films.append(
            {
                **film_payload(film_response(film)),
                "kind": "movie",
                "availability": offers.model_dump(mode="json") if offers else None,
                "availability_source": "used" if offers else "not_requested",
                "country": code,
            }
        )
    return _films_answer(films, found.total, "search_films_tool", {})


async def _airings_of(code: str, tmdb_id: int) -> dict[str, Any]:
    """Where to see a film on TV in the country's guide: its first broadcasts, how many.

    ``airings_total`` is ``None`` when it is not known (the guide was not read, or is still
    identifying its films): never a 0 that would say the film airs nowhere.
    """
    read = await airings_of(code, [tmdb_id])
    found = film_airings(read, tmdb_id)
    place = served_country(code)
    zone = ZoneInfo(place.zone) if place else None
    return {
        "airings": [
            airing_payload(airing, zone=zone, country=code)
            for airing in (found.airings if found else [])
        ],
        "airings_total": found.total if found else None,
        "tv_guide_until": guide_until(read, zone),
    }


@connector_tool(
    name="get_film_details",
    agent_name=AGENT_FILM,
    context_domain=CONTEXT_DOMAIN_FILMS,
    # One film in focus: the list it was picked from stays whole.
    context_save_mode=ContextSaveMode.CURRENT,
    category="read",
)
async def get_film_details_tool(
    tmdb_id: Annotated[int, TMDB_ID_DESCRIPTION],
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Read one film whole: synopsis, runtime, genres, release, cast and trailer."""
    config = validate_runtime_config(runtime, "get_film_details_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    if not 0 < tmdb_id <= MEDIA_TMDB_ID_MAX:
        return rejected_input(
            f"tmdb_id is a TMDB id: a whole number from 1 to {MEDIA_TMDB_ID_MAX}."
        )
    language = run_language(runtime)
    try:
        place = await _person_country(parse_user_id(config.user_id), country, language)
        if isinstance(place, UnifiedToolOutput):
            return place
        code, _preferences = place
        detail = await read_film_detail(tmdb_id, country_code=code, language=language)
        on_tv = await _airings_of(code, tmdb_id) if detail is not None else {}
    except Exception as exc:
        return cinema_failure(exc, "get_film_details_tool")
    if detail is None:
        return rejected_input("TMDB knows no such film.", ToolErrorCode.NOT_FOUND)
    payload = {
        **film_detail_payload(detail_response(detail)),
        **on_tv,
        **await film_offers(tmdb_id, code),
    }
    # TMDB's words are data: the header names none of them (ADR-347).
    return UnifiedToolOutput.data_success(
        message="One film read whole." + airings_note(payload.get("airings_total"), payload),
        registry_updates={payload["id"]: film_item(payload, "get_film_details_tool")},
        structured_data={"film": payload},
    )

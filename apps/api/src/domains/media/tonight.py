"""Tonight's picks (Media, lot I): ONE implementation, read by the AI and by the home card.

« Tonight » is the evening under way or ahead (``tonight_of``): its TV day's until it ends at
01:00, the next one's past it. The picks are DETERMINISTIC, read from the section's own doors:

- three broadcasts of tonight's prime time (each channel's first programme), still to end, on
  the person's favourite channels when one of them airs something, else on the guide's main
  channels (those it ranks; when it ranks none, the first page of its channels in its order);
- ranked by a matched film's TMDB rating first (counted only past the cinema's own minimum of
  votes, ``MEDIA_CINEMA_BEST_RATED_MIN_VOTES``), then the guide's own channel order, then the
  start and the channel id — so a tie always falls the same way;
- and the best-rated film showing at the cinema (its own view, ``best_rated``), « could not
  look » said apart from « nothing showing » and from « not served here » (ADR-292).
- at most one Stream film and one series from fresh cached regional offers, filtered by
  stored choices and preferring typed watchlist entries; no preparation is started here.

A guide that does not cover the whole evening never says it holds nothing. The person's kept
films airing tonight are read through the ONE airings door (``tv_airings.airings_of``) and kept
to the guide's own evening (``evening_bounds``, what the prime and late views read): a list
that claims a count only when every broadcast of the evening was identified, and never an
absence it cannot see.

The AI (``media/ai/tonight.py``) writes a reason for each pick; the home card
(``briefing/media_card.py``) shows them as they are. Neither ranks a second time.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from time import monotonic
from zoneinfo import ZoneInfo

import structlog

from src.core.constants import (
    MEDIA_AIRINGS_MAX,
    MEDIA_CINEMA_BEST_RATED_MIN_VOTES,
    MEDIA_TONIGHT_BROADCASTS,
    MEDIA_TONIGHT_KEPT_SHOWN,
    MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
)
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.cinema_api import film_response
from src.domains.media.cinema_service import CinemaUnavailable, read_cinema_view, read_genres
from src.domains.media.schemas import (
    CinemaFilmResponse,
    CinemaPickState,
    GuideState,
    KeptState,
    TonightPool,
    TvAiringResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    TvGuideResponse,
)
from src.domains.media.stream_preferences import StreamPreferenceValues
from src.domains.media.stream_tonight import StreamTonight, read_stream_tonight
from src.domains.media.tv_airings import GuideAirings
from src.domains.media.tv_guide import GuideQuery, guide_snapshot, read_guide
from src.domains.media.tv_windows import evening_bounds, tonight_of
from src.domains.media.views import CinemaView, TvView
from src.domains.media.works import WorkRef

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Candidate:
    """A broadcast of tonight's prime time, where the guide's read put it."""

    broadcast: TvBroadcastResponse
    channel: TvChannelResponse
    #: The guide's own channel order: the channel's position in the read.
    order: int


@dataclass(frozen=True, slots=True)
class TonightPicks:
    """Tonight's picks for one country, and what each source said.

    Attributes:
        country: The country the picks are for.
        zone: Its zone.
        tv_day: Tonight's TV day in the country (``tonight_of``), whatever the guide's state.
        guide_state: The guide's state as tonight may say it: ``ready`` when it was read, but
            ``unavailable`` for a guide that holds no pick and does not cover the evening.
        pool: Where the broadcasts come from; ``None`` when there is none.
        broadcasts: The picks, best first.
        cinema_state: What the cinema said.
        film: The best-rated film showing, when the cinema said one.
        film_genres: Its genres' names in the reader's language; empty when TMDB could not
            name them.
    """

    country: str
    zone: ZoneInfo
    tv_day: date
    guide_state: GuideState
    pool: TonightPool | None
    broadcasts: list[Candidate]
    cinema_state: CinemaPickState
    film: CinemaFilmResponse | None
    film_genres: list[str] = field(default_factory=list)
    stream: StreamTonight = field(default_factory=StreamTonight)


@dataclass(frozen=True, slots=True)
class KeptTonight:
    """The person's kept films airing tonight.

    Attributes:
        state: Why the block shows what it shows.
        airings: The first airings, in start order.
        found: How many airings tonight the read found (a cut of ``airings`` is stated from it).
        exact: Whether ``found`` is all of them: a guide not yet identified, a list cut or a
            coverage ending tonight makes it « at least » (ADR-185).
    """

    state: KeptState
    airings: list[TvAiringResponse] = field(default_factory=list)
    found: int = 0
    exact: bool = True


def kept_tonight(
    read: GuideAirings | None,
    *,
    kept: bool,
    zone: ZoneInfo,
    now: datetime,
    shown: int = MEDIA_TONIGHT_KEPT_SHOWN,
    asked: int = MEDIA_AIRINGS_MAX,
) -> KeptTonight:
    """The kept films' airings of tonight's evening, from one read of the airings door.

    Args:
        read: ``airings_of``'s answer for the person's kept films (``None``: not read).
        kept: Whether the person keeps any film.
        zone: The guide's zone (its evening is on its clock).
        now: The present: an airing over is not tonight's, one still on is.
        shown: How many airings to list.
        asked: How many airings of one film the read was asked for (a full list may hide more).

    Returns:
        What tonight holds, and why when it holds nothing.
    """
    if not kept:
        return KeptTonight("nothing_kept")
    if read is None:
        return KeptTonight("unavailable", exact=False)
    start, end = evening_bounds(tonight_of(now, zone), zone)
    tonight, cut = _evening_airings(read, start=start, end=end, now=now, asked=asked)
    exact = read.identified_before(end) and not cut and read.covered_until >= end
    if not tonight:
        return KeptTonight("empty") if exact else KeptTonight("unavailable", exact=False)
    return KeptTonight("used", tonight[:shown], len(tonight), exact)


def _evening_airings(
    read: GuideAirings, *, start: datetime, end: datetime, now: datetime, asked: int
) -> tuple[list[TvAiringResponse], bool]:
    """The airings of the evening, still to end, in start order; and whether a list was cut.

    A film's list cut before the evening ends may hold more of it than was read.
    """
    tonight = [
        airing
        for film in read.films.values()
        for airing in film.airings
        if start <= airing.broadcast.start_at < end and airing.broadcast.stop_at > now
    ]
    cut = any(
        len(film.airings) >= asked and film.airings[-1].broadcast.start_at < end
        for film in read.films.values()
    )
    tonight.sort(key=lambda airing: (airing.broadcast.start_at, airing.channel.source_id))
    return tonight, cut


def _credible_rating(broadcast: TvBroadcastResponse) -> float | None:
    """A matched film's rating, when enough people gave it to say anything."""
    film = broadcast.film
    if film is None or film.vote_average is None:
        return None
    return film.vote_average if film.vote_count >= MEDIA_CINEMA_BEST_RATED_MIN_VOTES else None


def _rank(candidate: Candidate) -> tuple[int, float, int, datetime, str]:
    rating = _credible_rating(candidate.broadcast)
    return (
        0 if rating is not None else 1,
        -(rating or 0.0),
        candidate.order,
        candidate.broadcast.start_at,
        candidate.channel.source_id,
    )


def rank_tonight(
    candidates: Sequence[Candidate], *, now: datetime, count: int = MEDIA_TONIGHT_BROADCASTS
) -> list[Candidate]:
    """Tonight's broadcasts, best first: a rated film, then the guide's channel order.

    Args:
        candidates: The prime time's broadcasts.
        now: The present: a broadcast already over is no pick.
        count: How many to keep.

    Returns:
        The picks, in order; every tie broken by the channel order, the start, the channel id.
    """
    still = [candidate for candidate in candidates if candidate.broadcast.stop_at > now]
    return sorted(still, key=_rank)[:count]


def candidates_of(guide: TvGuideResponse, *, main_only: bool) -> list[Candidate]:
    """The broadcasts of a prime-time read, each with its channel's place in the guide.

    Args:
        guide: A read of the prime view.
        main_only: Keep the channels the guide ranks (all of them when it ranks none).

    Returns:
        The candidates.
    """
    schedules = list(guide.channels)
    if main_only and any(schedule.channel.rank is not None for schedule in schedules):
        schedules = [schedule for schedule in schedules if schedule.channel.rank is not None]
    return [
        Candidate(broadcast, schedule.channel, order)
        for order, schedule in enumerate(schedules)
        for broadcast in schedule.broadcasts
    ]


async def _prime(code: str, channels: frozenset[str], day: date, now: datetime) -> TvGuideResponse:
    query = GuideQuery(
        country=code,
        view=TvView.PRIME,
        day=day,
        channels=channels,
        limit=MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
    )
    async with guide_snapshot() as db:
        return await read_guide(db, query, now=now)


async def _evening(
    code: str, favorites: Sequence[str], day: date, now: datetime
) -> tuple[TvGuideResponse, TonightPool, list[Candidate]]:
    """Tonight's picks from the favourite channels, else from the main ones."""
    if favorites:
        mine = await _prime(code, frozenset(favorites), day, now)
        picks = rank_tonight(candidates_of(mine, main_only=False), now=now)
        if picks:
            return mine, "favorites", picks
    main = await _prime(code, frozenset(), day, now)
    return main, "main", rank_tonight(candidates_of(main, main_only=True), now=now)


def _tonight_state(guide: TvGuideResponse, tonight: date, *, picked: bool) -> GuideState:
    """The guide's state as tonight's picks may say it: « nothing left » needs the evening.

    A source failing for days keeps its last generation, whose coverage ends sooner each day:
    with no pick, a guide that does not cover the whole evening reads as unavailable. The
    evening (to 01:00) is whole when the next TV day (from 06:00) is covered too.
    """
    if guide.state is not GuideState.READY or picked:
        return guide.state
    whole = tonight + timedelta(days=1) in guide.days
    return GuideState.READY if whole else GuideState.UNAVAILABLE


async def _cinema_pick(
    code: str, language: Language
) -> tuple[CinemaPickState, CinemaFilmResponse | None, list[str]]:
    """The best-rated film showing, and its genres' names; each absence said apart."""
    try:
        listing = await read_cinema_view(
            CinemaView.BEST_RATED, country_code=code, language=language
        )
    except CinemaUnavailable:
        # The instance's TMDB does not serve (switched off, no key): nothing was opened.
        return "disabled", None, []
    except TmdbError as error:
        logger.info("media_tonight_cinema_unread", error_type=type(error).__name__)
        return "unavailable", None, []
    if not listing.films:
        return "empty", None, []
    best = listing.films[0]
    try:
        names = {genre.id: genre.name for genre in await read_genres(language)}
    except CinemaUnavailable, TmdbError:
        names = {}
    genres = [names[genre_id] for genre_id in best.genre_ids if genre_id in names]
    return "used", film_response(best), genres


async def read_tonight(
    *,
    code: str,
    zone: ZoneInfo,
    favorites: Sequence[str],
    language: Language,
    now: datetime,
    stream_preferences: StreamPreferenceValues | None = None,
    kept_refs: Sequence[WorkRef] = (),
) -> TonightPicks:
    """Tonight's TV, cinema and cached Stream picks for a country.

    Args:
        code: A served country.
        zone: Its zone.
        favorites: The person's favourite channels (source ids), in their order.
        language: The reader's language (the film's words and its genres' names).
        now: The present.
        stream_preferences: Detached Stream choices; defaults when never chosen.
        kept_refs: Typed watchlist identities, preferred within the chosen Stream view.

    Returns:
        The picks, and what the guide and the cinema said.
    """
    started = monotonic()
    tonight = tonight_of(now, zone)
    guide, pool, picks = await _evening(code, favorites, tonight, now)
    cinema_state, film, film_genres = await _cinema_pick(code, language)
    stream_now = now.astimezone(UTC) + timedelta(seconds=max(0.0, monotonic() - started))
    stream = await read_stream_tonight(
        code=code,
        language=language,
        now=stream_now,
        today=stream_now.astimezone(zone).date(),
        kept_refs=kept_refs,
        preferences=stream_preferences or StreamPreferenceValues(),
    )
    return TonightPicks(
        country=code,
        zone=zone,
        tv_day=tonight,
        guide_state=_tonight_state(guide, tonight, picked=bool(picks)),
        pool=pool if picks else None,
        broadcasts=picks,
        cinema_state=cinema_state,
        film=film,
        film_genres=film_genres,
        stream=stream,
    )


__all__ = [
    "Candidate",
    "KeptTonight",
    "TonightPicks",
    "candidates_of",
    "kept_tonight",
    "rank_tonight",
    "read_tonight",
]

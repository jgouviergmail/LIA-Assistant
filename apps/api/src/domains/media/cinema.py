"""The cinema's views and a film's projection, as pure functions (design 2026-11-26).

Facts these rest on, measured on TMDB (2026-11-26):

- a REGIONAL list's ``release_date`` is the region's first theatrical date (15 of 15
  French « now playing » and « upcoming » films), so « released » needs no extra call;
- « now playing » carries films not yet released (its window ran to 2 December on
  26 November): a released view filters on the date, never on the endpoint's name;
- ``top_rated`` is TMDB's all-time ranking, never « best rated at the cinema »: that
  view ranks what is showing, from a floor of votes;
- a detail with its credits, videos, release dates and translations weighs about
  100 KB: only what the page and the assistant show leaves this module.

The models are the cached form AND the shape the API serves: one projection, read
back through validation, so a cache entry that no longer fits is a miss.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Any, Final, Literal, assert_never

from pydantic import BaseModel, ConfigDict, Field, computed_field

from src.core.constants import (
    MEDIA_CINEMA_BEST_RATED_MIN_VOTES,
    MEDIA_CINEMA_CAST_MAX,
    MEDIA_CINEMA_CERTIFICATION_MAX_CHARS,
    MEDIA_CINEMA_DIRECTORS_MAX,
    MEDIA_CINEMA_GEMS_MIN_RATING,
    MEDIA_CINEMA_GEMS_MIN_VOTES,
    MEDIA_CINEMA_OVERVIEW_MAX_CHARS,
    MEDIA_CINEMA_PRODUCERS_MAX,
    MEDIA_CINEMA_TEXT_MAX_CHARS,
    TMDB_PAGE_MAX,
)
from src.domains.media.cinema_origins import origin_countries_from
from src.domains.media.tv_normalization import clean_line
from src.domains.media.views import CinemaView

#: A TMDB image path: one file at the CDN's root. SVG is refused on purpose: the
#: proxy serves what it fetched, and a vector image is a document.
_IMAGE_PATH_RE: Final = re.compile(r"^/[A-Za-z0-9]{1,64}\.(?:jpg|png)$")
_YOUTUBE_KEY_RE: Final = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_LANGUAGE_RE: Final = re.compile(r"^[a-z]{2}$")
#: TMDB's release types a cinema shows: limited (2) and theatrical (3).
_RELEASE_KINDS: Final[Mapping[int, Literal["limited", "theatrical"]]] = {
    2: "limited",
    3: "theatrical",
}
#: TMDB's catalogue is most complete in English: a film with no synopsis or trailer in
#: the person's language shows the English one, its language stated. A content
#: fallback of a third-party catalogue, never a language anybody is written to.
TMDB_FALLBACK_LANGUAGE: Final = "en"
#: How a trailer is preferred: its kind first.
_VIDEO_KINDS: Final = ("Trailer", "Teaser")
_RUNTIME_MAX_MINUTES: Final = 1000
#: The widest integer a film fact may be: what a PostgreSQL INTEGER column stores
#: (an id or a count past it would fail the write of every decision of its batch).
_INT32_MAX: Final = 2**31 - 1


class Film(BaseModel):
    """A film as a list gives it."""

    model_config = ConfigDict(frozen=True)

    tmdb_id: int = Field(description="TMDB's id of the film.")
    title: str = Field(description="Its title in the requested language, else the original.")
    original_title: str | None = Field(default=None, description="Its original title.")
    original_language: str | None = Field(
        default=None, description="ISO 639-1 code of its original language."
    )
    release_date: date | None = Field(
        default=None,
        description=(
            "The region's first theatrical date on a regional list; the primary date on a detail."
        ),
    )
    overview: str | None = Field(default=None, description="Its synopsis, when TMDB has one.")
    poster_path: str | None = Field(default=None, description="TMDB image path of its poster.")
    backdrop_path: str | None = Field(default=None, description="TMDB image path of its backdrop.")
    genre_ids: tuple[int, ...] = Field(default=(), description="Its TMDB genre ids.")
    vote_average: float | None = Field(
        default=None, description="TMDB users' mean rating out of 10; none before a first vote."
    )
    vote_count: int = Field(default=0, description="How many TMDB users rated it.")
    popularity: float = Field(default=0.0, description="TMDB's popularity score.")


class Trailer(BaseModel):
    """The video a film's page offers to watch, on YouTube (never embedded)."""

    model_config = ConfigDict(frozen=True)

    key: str = Field(description="The YouTube video id.")
    name: str | None = Field(default=None, description="The video's title.")
    kind: Literal["Trailer", "Teaser"] = Field(description="TMDB's kind of video.")
    language: str | None = Field(default=None, description="ISO 639-1 code of its language.")
    official: bool = Field(default=False, description="Whether TMDB marks it official.")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def url(self) -> str:
        """Where it plays."""
        return f"https://www.youtube.com/watch?v={self.key}"


class Person(BaseModel):
    """Someone in a film's credits."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="Their name.")
    role: str | None = Field(default=None, description="The character they play, for the cast.")
    profile_path: str | None = Field(default=None, description="TMDB image path of their photo.")


class FilmDetail(BaseModel):
    """What the page and the assistant show of one film."""

    model_config = ConfigDict(frozen=True)

    film: Film = Field(description="The film; its overview falls back to another language.")
    overview_language: str | None = Field(
        default=None, description="ISO 639-1 code of the overview's language, when there is one."
    )
    runtime_minutes: int | None = Field(default=None, description="Its runtime in minutes.")
    genres: tuple[str, ...] = Field(default=(), description="Its genres in the requested language.")
    tagline: str | None = Field(default=None, description="Its tagline.")
    regional_release: date | None = Field(
        default=None, description="Its first theatrical date in the region."
    )
    regional_release_kind: Literal["limited", "theatrical"] | None = Field(
        default=None, description="Whether that first release is limited or theatrical."
    )
    certification: str | None = Field(default=None, description="The region's age certification.")
    directors: tuple[Person, ...] = Field(default=(), description="Who directed it.")
    producers: tuple[Person, ...] = Field(default=(), description="Who produced it.")
    origin_countries: tuple[str, ...] = Field(
        default=(), description="ISO 3166-1 codes of the countries it comes from."
    )
    cast: tuple[Person, ...] = Field(default=(), description="Its main cast, in billing order.")
    trailer: Trailer | None = Field(default=None, description="The trailer offered, if any.")


@dataclass(frozen=True, slots=True)
class CinemaLists:
    """A region's lists, read whole, and the country's calendar."""

    now_playing: Sequence[Film]
    upcoming: Sequence[Film]
    today: date
    release_weekday: int


# --- reading TMDB's answers ---------------------------------------------------------


def _mapping(raw: object) -> Mapping[str, Any]:
    return raw if isinstance(raw, dict) else {}


def _items(raw: object) -> list[Any]:
    return raw if isinstance(raw, list) else []


def _text(raw: object, max_chars: int) -> str | None:
    return clean_line(raw, max_chars) if isinstance(raw, str) else None


def _whole(raw: object) -> int | None:
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else None


def _number(raw: object) -> float | None:
    """A finite number (Python's JSON reader accepts ``NaN``, which no sort survives)."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    value = float(raw)
    return value if math.isfinite(value) else None


def _day(raw: object) -> date | None:
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _language(raw: object) -> str | None:
    return raw if isinstance(raw, str) and _LANGUAGE_RE.fullmatch(raw) else None


def image_path(raw: object) -> str | None:
    """A TMDB image path the proxy may serve, or ``None``."""
    return raw if isinstance(raw, str) and _IMAGE_PATH_RE.fullmatch(raw) else None


def film_from(entry: Mapping[str, Any]) -> Film | None:
    """A list entry as a :class:`Film`, or ``None`` when it is not one."""
    tmdb_id = _whole(entry.get("id"))
    title = _text(entry.get("title"), MEDIA_CINEMA_TEXT_MAX_CHARS)
    if tmdb_id is None or not 0 < tmdb_id <= _INT32_MAX or title is None:
        return None
    votes = min(max(_whole(entry.get("vote_count")) or 0, 0), _INT32_MAX)
    return Film(
        tmdb_id=tmdb_id,
        title=title,
        original_title=_text(entry.get("original_title"), MEDIA_CINEMA_TEXT_MAX_CHARS),
        original_language=_language(entry.get("original_language")),
        release_date=_day(entry.get("release_date")),
        overview=_text(entry.get("overview"), MEDIA_CINEMA_OVERVIEW_MAX_CHARS),
        poster_path=image_path(entry.get("poster_path")),
        backdrop_path=image_path(entry.get("backdrop_path")),
        genre_ids=tuple(g for g in _items(entry.get("genre_ids")) if _whole(g) is not None),
        # TMDB answers 0.0 before a first vote: no rating, not the worst one.
        vote_average=_number(entry.get("vote_average")) if votes else None,
        vote_count=votes,
        popularity=_number(entry.get("popularity")) or 0.0,
    )


def films_from(payload: Mapping[str, Any]) -> list[Film]:
    """Every readable film of one list page (an unreadable entry is skipped)."""
    return [
        film
        for entry in _items(payload.get("results"))
        if isinstance(entry, dict) and (film := film_from(entry)) is not None
    ]


def total_pages(payload: Mapping[str, Any]) -> int:
    """How many pages a list says it has, within what TMDB serves."""
    pages = _whole(payload.get("total_pages")) or 1
    return min(max(pages, 1), TMDB_PAGE_MAX)


def total_results(payload: Mapping[str, Any]) -> int:
    """How many films a search says it found, exactly (zero when it says nothing)."""
    return max(_whole(payload.get("total_results")) or 0, 0)


# --- the views ----------------------------------------------------------------------


def release_week(today: date, weekday: int) -> tuple[date, date]:
    """The release week containing ``today``: from its release weekday, seven days."""
    start = today - timedelta(days=(today.weekday() - weekday) % 7)
    return start, start + timedelta(days=6)


def _unique(films: Iterable[Film]) -> list[Film]:
    seen: set[int] = set()
    kept: list[Film] = []
    for film in films:
        if film.tmdb_id not in seen:
            seen.add(film.tmdb_id)
            kept.append(film)
    return kept


def _by_popularity(films: Iterable[Film]) -> list[Film]:
    return sorted(films, key=lambda f: (-f.popularity, f.tmdb_id))


def _released(lists: CinemaLists) -> tuple[list[Film], list[Film]]:
    """The films out by today: (this release week's, earlier ones)."""
    start, _end = release_week(lists.today, lists.release_weekday)
    this_week: list[Film] = []
    earlier: list[Film] = []
    for film in _unique(lists.now_playing):
        day = film.release_date
        if day is not None and day <= lists.today:
            (this_week if day >= start else earlier).append(film)
    return this_week, earlier


def _upcoming(lists: CinemaLists) -> list[Film]:
    later = [
        (day, film)
        for film in _unique([*lists.upcoming, *lists.now_playing])
        if (day := film.release_date) is not None and day > lists.today
    ]
    later.sort(key=lambda pair: (pair[0], -pair[1].popularity, pair[1].tmdb_id))
    return [film for _when, film in later]


def _best_rated(showing: Sequence[Film]) -> list[Film]:
    rated = [
        film
        for film in showing
        if film.vote_average is not None and film.vote_count >= MEDIA_CINEMA_BEST_RATED_MIN_VOTES
    ]
    return sorted(rated, key=lambda f: (-(f.vote_average or 0.0), -f.vote_count, f.tmdb_id))


def _gems(showing: Sequence[Film]) -> list[Film]:
    """Well rated, by enough people, and less popular than half of what is showing."""
    if not showing:
        return []
    cut = median(film.popularity for film in showing)
    gems = [
        film
        for film in showing
        if (film.vote_average or 0.0) >= MEDIA_CINEMA_GEMS_MIN_RATING
        and film.vote_count >= MEDIA_CINEMA_GEMS_MIN_VOTES
        and film.popularity < cut
    ]
    return sorted(gems, key=lambda f: (-(f.vote_average or 0.0), f.tmdb_id))


def select_view(view: CinemaView, lists: CinemaLists) -> list[Film]:
    """The films of one view, in their order; every order ends on the TMDB id.

    Args:
        view: The view.
        lists: The region's lists and calendar.

    Returns:
        The films (a film listed twice counts once).
    """
    this_week, earlier = _released(lists)
    showing = [*this_week, *earlier]
    match view:
        case CinemaView.ALL:
            return _by_popularity(showing)
        case CinemaView.THIS_WEEK:
            return _by_popularity(this_week)
        case CinemaView.STILL_SHOWING:
            return _by_popularity(earlier)
        case CinemaView.UPCOMING:
            return _upcoming(lists)
        case CinemaView.BEST_RATED:
            return _best_rated(showing)
        case CinemaView.GEMS:
            return _gems(showing)
        case _:
            assert_never(view)


def with_genres(films: Iterable[Film], genre_ids: frozenset[int]) -> list[Film]:
    """The films carrying at least one of ``genre_ids`` (no filter when empty)."""
    if not genre_ids:
        return list(films)
    return [film for film in films if genre_ids.intersection(film.genre_ids)]


# --- a film's detail ----------------------------------------------------------------


def _trailer(video: object) -> Trailer | None:
    entry = _mapping(video)
    kind, key = entry.get("type"), entry.get("key")
    if entry.get("site") != "YouTube" or kind not in _VIDEO_KINDS:
        return None
    if not isinstance(key, str) or not _YOUTUBE_KEY_RE.fullmatch(key):
        return None
    return Trailer(
        key=key,
        name=_text(entry.get("name"), MEDIA_CINEMA_TEXT_MAX_CHARS),
        kind="Trailer" if kind == "Trailer" else "Teaser",
        language=_language(entry.get("iso_639_1")),
        official=entry.get("official") is True,
    )


def choose_trailer(videos: Iterable[object], language: str) -> Trailer | None:
    """The best YouTube trailer: a trailer before a teaser, official first, then the
    person's language, then English, then any; TMDB's order breaks a tie.

    Args:
        videos: TMDB's ``videos.results``.
        language: The person's language, ISO 639-1 (``fr``).

    Returns:
        The trailer, or ``None`` when TMDB lists no usable YouTube trailer or teaser.
    """
    best: tuple[tuple[int, int, int], Trailer] | None = None
    for video in videos:
        trailer = _trailer(video)
        if trailer is None:
            continue
        fallback = trailer.language == TMDB_FALLBACK_LANGUAGE
        spoken = 0 if trailer.language == language else 1 if fallback else 2
        rank = (_VIDEO_KINDS.index(trailer.kind), 0 if trailer.official else 1, spoken)
        if best is None or rank < best[0]:
            best = (rank, trailer)
    return best[1] if best is not None else None


@dataclass(frozen=True, slots=True)
class _Release:
    day: date | None
    kind: int | None
    certification: str | None


def _region_releases(payload: Mapping[str, Any], region: str) -> list[_Release]:
    """The region's entries of ``release_dates``, in TMDB's order."""
    for entry in map(_mapping, _items(_mapping(payload.get("release_dates")).get("results"))):
        if entry.get("iso_3166_1") == region:
            return [
                _Release(
                    day=_day(item.get("release_date")),
                    kind=_whole(item.get("type")),
                    certification=_text(
                        item.get("certification"), MEDIA_CINEMA_CERTIFICATION_MAX_CHARS
                    ),
                )
                for item in map(_mapping, _items(entry.get("release_dates")))
            ]
    return []


def _first_theatrical(releases: Sequence[_Release]) -> tuple[date, int] | None:
    dated = [
        (release.day, release.kind)
        for release in releases
        if release.day is not None and release.kind is not None and release.kind in _RELEASE_KINDS
    ]
    return min(dated) if dated else None


def _certification(releases: Sequence[_Release]) -> str | None:
    """A theatrical release's certification first, else any the region states."""
    ordered = sorted(releases, key=lambda release: release.kind not in _RELEASE_KINDS)
    return next((release.certification for release in ordered if release.certification), None)


def _people(
    entries: Iterable[object], *, role_key: str | None, limit: int, job: str | None = None
) -> tuple[Person, ...]:
    people: list[Person] = []
    for raw in entries:
        entry = _mapping(raw)
        name = _text(entry.get("name"), MEDIA_CINEMA_TEXT_MAX_CHARS)
        if name is None or (job is not None and entry.get("job") != job):
            continue
        role = _text(entry.get(role_key), MEDIA_CINEMA_TEXT_MAX_CHARS) if role_key else None
        people.append(
            Person(name=name, role=role, profile_path=image_path(entry.get("profile_path")))
        )
        if len(people) >= limit:
            break
    return tuple(people)


#: TMDB's own codes that are no ISO 639 code, read at this boundary as the language they
#: name: « cn » is TMDB's Cantonese (ISO 639-3 « yue »).
_TMDB_LANGUAGES: Final[dict[str, str]] = {"cn": "yue"}


def _translated_overviews(payload: Mapping[str, Any]) -> dict[str, str]:
    found: dict[str, str] = {}
    for entry in map(_mapping, _items(_mapping(payload.get("translations")).get("translations"))):
        code = _language(entry.get("iso_639_1"))
        text = _text(_mapping(entry.get("data")).get("overview"), MEDIA_CINEMA_OVERVIEW_MAX_CHARS)
        if code is not None and text is not None:
            found.setdefault(code, text)
    return found


def _overview(payload: Mapping[str, Any], language: str) -> tuple[str | None, str | None]:
    """The synopsis in the person's language, else English, else the original language's.

    The person's language first in every form TMDB holds: its answer for their country, else
    another country's translation in their language (a Mexican film's own Spanish for a
    reader in Spain). English comes before the original language: more people read it than
    any one original language, and the overview's language is stated either way.
    """
    own = _text(payload.get("overview"), MEDIA_CINEMA_OVERVIEW_MAX_CHARS)
    if own is not None:
        return own, language
    translated = _translated_overviews(payload)
    for code in (language, TMDB_FALLBACK_LANGUAGE, _language(payload.get("original_language"))):
        if code is not None and code in translated:
            return translated[code], _TMDB_LANGUAGES.get(code, code)
    return None, None


def genres_from(raw: object) -> list[tuple[int, str]]:
    """The readable (id, name) pairs of a TMDB ``genres`` list, in its order."""
    genres: list[tuple[int, str]] = []
    for item in map(_mapping, _items(raw)):
        genre_id = _whole(item.get("id"))
        name = _text(item.get("name"), MEDIA_CINEMA_TEXT_MAX_CHARS)
        if genre_id is not None and name is not None:
            genres.append((genre_id, name))
    return genres


def runtime_minutes(raw: object) -> int | None:
    """A runtime TMDB states, in minutes, when it is a possible one."""
    minutes = _whole(raw)
    return minutes if minutes is not None and 0 < minutes < _RUNTIME_MAX_MINUTES else None


def film_detail_from(
    payload: Mapping[str, Any], *, region: str, language: str
) -> FilmDetail | None:
    """A detail answer (credits, videos, release dates and translations appended) as a
    :class:`FilmDetail`.

    Args:
        payload: TMDB's ``/movie/{id}`` answer with its appended resources.
        region: The country, ISO 3166-1 (release date and certification).
        language: The person's language, ISO 639-1.

    Returns:
        The detail, or ``None`` when the answer is not a film.
    """
    genres = genres_from(payload.get("genres"))
    film = film_from({**payload, "genre_ids": [genre_id for genre_id, _name in genres]})
    if film is None:
        return None
    overview, overview_language = _overview(payload, language)
    releases = _region_releases(payload, region)
    first = _first_theatrical(releases)
    credits = _mapping(payload.get("credits"))
    return FilmDetail(
        film=film.model_copy(update={"overview": overview}),
        overview_language=overview_language,
        runtime_minutes=runtime_minutes(payload.get("runtime")),
        genres=tuple(name for _genre_id, name in genres),
        tagline=_text(payload.get("tagline"), MEDIA_CINEMA_TEXT_MAX_CHARS),
        regional_release=first[0] if first else None,
        regional_release_kind=_RELEASE_KINDS[first[1]] if first else None,
        certification=_certification(releases),
        directors=_people(
            _items(credits.get("crew")),
            role_key=None,
            limit=MEDIA_CINEMA_DIRECTORS_MAX,
            job="Director",
        ),
        producers=_people(
            _items(credits.get("crew")),
            role_key=None,
            limit=MEDIA_CINEMA_PRODUCERS_MAX,
            job="Producer",
        ),
        origin_countries=origin_countries_from(payload),
        cast=_people(
            _items(credits.get("cast")), role_key="character", limit=MEDIA_CINEMA_CAST_MAX
        ),
        trailer=choose_trailer(_items(_mapping(payload.get("videos")).get("results")), language),
    )

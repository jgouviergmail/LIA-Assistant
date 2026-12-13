"""A search in plain words (lot H): what the person typed, read as the page's OWN filters.

The model is handed the tab's vocabulary — the guide's views, covered days, genres, moments and
channels, or the cinema's views and TMDB's genres in the person's language — and answers with
values from it. The code then resolves each value against that vocabulary: a view, a day or a
genre the vocabulary does not hold, a channel no name of the guide matches, is set aside and
COUNTED (``unmatched``), never echoed back. The page applies what was resolved as its filters,
shown and editable, and reads deterministically. One call per search, nothing kept; the words
reach the model only, never a log.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.constants import (
    MEDIA_CURATOR_LLM_TYPE,
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_TV_SEARCH_MAX_CHARS,
)
from src.core.exceptions import raise_service_not_set_up
from src.core.i18n_types import Language
from src.core.local_day import local_today
from src.core.prompt_store import read_prompt_file
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.ai.answers import SearchFilters
from src.domains.media.ai.door import (
    Answered,
    MediaAIFeature,
    MediaAIRun,
    MediaAISection,
    media_ai_click,
)
from src.domains.media.ai.facts import weekday_name
from src.domains.media.ai.llm import ask_media_slot
from src.domains.media.ai.schemas import (
    CinemaSearchFilters,
    CinemaTabView,
    SearchAnswer,
    SearchChannel,
    SearchRequest,
    TvSearchFilters,
)
from src.domains.media.ai.search_values import Resolution, value_table
from src.domains.media.ai.stream_search import (
    StreamVocabulary,
    resolve_stream,
    stream_vocabulary,
    stream_vocabulary_block,
)
from src.domains.media.ai.works import served_country, tmdb_failed
from src.domains.media.cinema_origins import CinemaOrigin, origins_line
from src.domains.media.cinema_service import CinemaUnavailable, read_genres
from src.domains.media.stream_models import stream_views_line
from src.domains.media.stream_platforms import STREAM_PLATFORMS
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_guide import active_guide, guide_snapshot, read_channels
from src.domains.media.tv_windows import SLICE_BOUNDS, TimeSlice, covered_days, tonight_of
from src.domains.media.views import CinemaView, TvView

SEARCH_PROMPT: Final = "media_search"
#: The catalogue each tab's words are read against, as the consultation register names it:
#: the guide's channels, TMDB's film genres, and both of Stream's (films and series).
TAB_SECTIONS: Final[dict[str, tuple[MediaAISection, ...]]] = {
    "tv": ("guide",),
    "cinema": ("film",),
    "stream": ("film", "series"),
}
#: The cinema tab's views as the page names them: the API's, and the person's own list.
CINEMA_TAB_VIEWS: Final[tuple[CinemaTabView, ...]] = (*CinemaView, "watchlist")
#: The genres a search may set: the page's chips, which invite no adult content.
SEARCHABLE_TV_GENRES: Final[tuple[TvGenre, ...]] = tuple(
    genre for genre in TvGenre if genre is not TvGenre.ADULT
)


@dataclass(frozen=True, slots=True)
class TvVocabulary:
    """What the guide's filters may hold, read from its active generation."""

    days: tuple[date, ...] = ()
    channels: tuple[SearchChannel, ...] = ()
    #: Whether the guide gives categories at all: without them, no genre filter can hold.
    genres_available: bool = False


@dataclass(frozen=True, slots=True)
class CinemaVocabulary:
    """What the cinema's filters may hold: TMDB's genres, named in the person's language."""

    genres: tuple[tuple[int, str], ...] = ()


def resolve_tv(filters: SearchFilters, vocabulary: TvVocabulary) -> tuple[TvSearchFilters, int]:
    """The guide's filters a model's answer names, and how many of its values named nothing.

    Args:
        filters: What the model answered.
        vocabulary: The guide's own vocabulary.

    Returns:
        The filters, and the count of values set aside.
    """
    resolution = Resolution()
    words = " ".join((filters.title_words or "").split())[:MEDIA_TV_SEARCH_MAX_CHARS].strip()
    # A guide without categories files every broadcast under « other »: a genre filter on it
    # would empty the page, behind a row of chips the page does not draw.
    genres = SEARCHABLE_TV_GENRES if vocabulary.genres_available else ()
    tv = TvSearchFilters(
        view=resolution.one(filters.view, value_table([(view.value, view) for view in TvView])),
        day=resolution.one(
            filters.day, value_table([(day.isoformat(), day) for day in vocabulary.days])
        ),
        genres=resolution.many(filters.genres, value_table([(g.value, g) for g in genres])),
        slices=resolution.many(filters.moments, value_table([(s.value, s) for s in TimeSlice])),
        channels=resolution.many(
            filters.channels, value_table([(c.name, c) for c in vocabulary.channels]), bare=False
        ),
        search=words or None,
    )
    return tv, resolution.unmatched


def resolve_cinema(
    filters: SearchFilters, vocabulary: CinemaVocabulary
) -> tuple[CinemaSearchFilters, int]:
    """The cinema's filters a model's answer names, and how many of its values named nothing.

    What only the guide's filters hold (a day, a moment, a channel, title words) is not the
    cinema's, so it is set aside without being counted: the prompt asked for none of it.

    Args:
        filters: What the model answered.
        vocabulary: TMDB's genres in the person's language.

    Returns:
        The filters, and the count of values set aside.
    """
    resolution = Resolution()
    cinema = CinemaSearchFilters(
        view=resolution.one(filters.view, value_table([(str(v), v) for v in CINEMA_TAB_VIEWS])),
        genres=resolution.many(
            filters.genres, value_table([(n, i) for i, n in vocabulary.genres]), bare=False
        ),
        origin=resolution.one(filters.origin, value_table([(o.value, o) for o in CinemaOrigin])),
    )
    return cinema, resolution.unmatched


def moments_line() -> str:
    """The moments and their local start-time bounds, from the guide's own table."""
    return ", ".join(
        f"{moment.value} ({start:%H:%M}-{end:%H:%M})"
        for moment, (start, end) in SLICE_BOUNDS.items()
    )


def vocabulary_block(vocabulary: TvVocabulary | CinemaVocabulary | StreamVocabulary) -> str:
    """The tab's own values, listed for the model below the marker."""
    if isinstance(vocabulary, StreamVocabulary):
        return stream_vocabulary_block(vocabulary)
    if isinstance(vocabulary, CinemaVocabulary):
        names = ", ".join(name for _genre_id, name in vocabulary.genres) or "none"
        return f"Cinema genres: {names}"
    days = ", ".join(f"{day.isoformat()} ({weekday_name(day)})" for day in vocabulary.days)
    channels = ", ".join(channel.name for channel in vocabulary.channels)
    genres = ", ".join(g.value for g in SEARCHABLE_TV_GENRES) if vocabulary.genres_available else ""
    return (
        f"Covered days: {days or 'none'}\n"
        f"TV genres of this guide: {genres or 'none'}\n"
        f"Channels: {channels or 'none'}"
    )


def render_search_prompt(
    text: str,
    tab: str,
    vocabulary: TvVocabulary | CinemaVocabulary | StreamVocabulary,
    zone: ZoneInfo,
    now: datetime,
) -> str:
    """The search's prompt, its vocabulary and the person's words filled.

    « Today » is the person's calendar, as everywhere a model reads it; « tonight »
    the evening still running until 01:00, then the one ahead (``tonight_of``): at
    02:09 the TV day was still yesterday, and « tomorrow » named today.
    """
    today = local_today(now, zone)
    return read_prompt_file(SEARCH_PROMPT).format(
        title_words_max_chars=(
            MEDIA_FILM_SEARCH_MAX_CHARS if tab == "stream" else MEDIA_TV_SEARCH_MAX_CHARS
        ),
        stream_views=stream_views_line(),
        stream_platforms=", ".join(
            f"{key.value} ({value.name})" for key, value in STREAM_PLATFORMS.items()
        ),
        moments=moments_line(),
        origins=origins_line(),
        tab=tab,
        today=f"{today.isoformat()} ({weekday_name(today)})",
        tonight=tonight_of(now, zone).isoformat(),
        vocabulary=vocabulary_block(vocabulary),
        text=text,
    )


async def _tv_vocabulary(code: str, zone: ZoneInfo, now: datetime) -> TvVocabulary:
    async with guide_snapshot() as db:
        guide = await active_guide(db, code)
        listed = await read_channels(db, code)
    generation = guide.generation if guide else None
    coverage = generation.coverage_end if generation else None
    return TvVocabulary(
        days=tuple(covered_days(coverage, now=now, zone=zone)) if coverage else (),
        channels=tuple(SearchChannel(source_id=c.source_id, name=c.name) for c in listed.channels),
        genres_available=generation is not None and generation.categorized_count > 0,
    )


async def _cinema_vocabulary(language: Language) -> CinemaVocabulary:
    try:
        genres = await read_genres(language)
    except CinemaUnavailable as unavailable:
        raise_service_not_set_up("tmdb", unavailable.reason)
    except TmdbError as error:
        tmdb_failed(error)
    return CinemaVocabulary(genres=tuple((genre.id, genre.name) for genre in genres))


async def search_in_plain_words(
    request: SearchRequest, *, user_id: UUID, language: Language, code: str, now: datetime
) -> Answered[SearchAnswer]:
    """The page's filters read from what the person typed.

    Args:
        request: The words and the tab they were typed on.
        user_id: The account that clicked: it pays.
        language: The reader's language, canonical.
        code: The country the page reads.
        now: The present.

    Returns:
        The filters, the count of values set aside, and what it cost.
    """
    async with media_ai_click(MediaAIFeature.SEARCH) as click:
        zone = served_country(code)
        vocabulary = await click.read(
            _vocabulary(request.tab, code, zone, now, language), *TAB_SECTIONS[request.tab]
        )
        prompt = render_search_prompt(request.text, request.tab, vocabulary, zone, now)

        async def filters(run: MediaAIRun) -> SearchAnswer:
            said = await ask_media_slot(run, prompt, SearchFilters)
            if isinstance(vocabulary, StreamVocabulary):
                stream, unmatched = resolve_stream(said, vocabulary)
                return SearchAnswer(tab="stream", stream=stream, unmatched=unmatched)
            if isinstance(vocabulary, CinemaVocabulary):
                cinema, unmatched = resolve_cinema(said, vocabulary)
                return SearchAnswer(tab="cinema", cinema=cinema, unmatched=unmatched)
            tv, unmatched = resolve_tv(said, vocabulary)
            return SearchAnswer(tab="tv", tv=tv, unmatched=unmatched)

        return await click.ask(
            user_id=user_id, language=language, slot=MEDIA_CURATOR_LLM_TYPE, work=filters
        )


async def _vocabulary(
    tab: str, code: str, zone: ZoneInfo, now: datetime, language: Language
) -> TvVocabulary | CinemaVocabulary | StreamVocabulary:
    """An explicit third tab, never an else branch that silently reads Cinema or TV."""
    if tab == "stream":
        return await stream_vocabulary(language)
    if tab == "cinema":
        return await _cinema_vocabulary(language)
    return await _tv_vocabulary(code, zone, now)


__all__ = [
    "CINEMA_TAB_VIEWS",
    "SEARCHABLE_TV_GENRES",
    "CinemaVocabulary",
    "TvVocabulary",
    "moments_line",
    "render_search_prompt",
    "resolve_cinema",
    "resolve_tv",
    "search_in_plain_words",
    "vocabulary_block",
]

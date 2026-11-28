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

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.constants import (
    MEDIA_CURATOR_LLM_TYPE,
    MEDIA_TV_FILTER_VALUES_MAX,
    MEDIA_TV_SEARCH_MAX_CHARS,
)
from src.core.exceptions import raise_service_not_set_up
from src.core.i18n_types import Language
from src.core.prompt_store import read_prompt_file
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.ai.answers import SearchFilters
from src.domains.media.ai.door import Answered, MediaAIFeature, MediaAIRun, media_ai_click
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
from src.domains.media.ai.works import served_country, tmdb_failed
from src.domains.media.cinema_origins import CinemaOrigin, origins_line
from src.domains.media.cinema_service import CinemaUnavailable, read_genres
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_guide import active_guide, guide_snapshot, read_channels
from src.domains.media.tv_windows import SLICE_BOUNDS, TimeSlice, covered_days, tv_day_of
from src.domains.media.views import CinemaView, TvView
from src.domains.shared.text_normalization import normalize_search_text

SEARCH_PROMPT: Final = "media_search"
#: The cinema tab's views as the page names them: the API's, and the person's own list.
CINEMA_TAB_VIEWS: Final[tuple[CinemaTabView, ...]] = (*CinemaView, "watchlist")
#: The genres a search may set: the page's chips, which invite no adult content.
SEARCHABLE_TV_GENRES: Final[tuple[TvGenre, ...]] = tuple(
    genre for genre in TvGenre if genre is not TvGenre.ADULT
)
#: What may follow a listed value in the prompt: its explanation in parentheses, or after « = ».
_ANNOTATION = re.compile(r"\s*(?:\(.*|=.*)$")


@dataclass(frozen=True, slots=True)
class TvVocabulary:
    """What the guide's filters may hold, read from its active generation."""

    today: date
    days: tuple[date, ...] = ()
    channels: tuple[SearchChannel, ...] = ()
    #: Whether the guide gives categories at all: without them, no genre filter can hold.
    genres_available: bool = False


@dataclass(frozen=True, slots=True)
class CinemaVocabulary:
    """What the cinema's filters may hold: TMDB's genres, named in the person's language."""

    genres: tuple[tuple[int, str], ...] = ()


@dataclass(slots=True)
class _Resolution:
    """How many of a model's values named nothing, counted while they are read."""

    unmatched: int = 0

    def one[T](self, value: str | None, table: dict[str, T], *, bare: bool = True) -> T | None:
        """The member a value names, or ``None``; a value naming nothing is counted.

        Args:
            value: What the model answered.
            table: The vocabulary, keyed by folded name.
            bare: Read the value without an annotation its listing gave it (a day's weekday,
                a moment's hours, a genre's meaning); a channel's or a genre's NAME is whole.

        Returns:
            The member, or ``None``.
        """
        if value is None or not value.strip():
            return None
        spelled = _ANNOTATION.sub("", value.strip()) if bare else value.strip()
        found = table.get(normalize_search_text(spelled))
        if found is None:
            self.unmatched += 1
        return found

    def many[T](self, values: Sequence[str], table: dict[str, T], *, bare: bool = True) -> list[T]:
        """The members values name, once each, in their order, cut to the filter's count."""
        found: list[T] = []
        for value in values:
            member = self.one(value, table, bare=bare)
            if member is not None and member not in found:
                found.append(member)
        return found[:MEDIA_TV_FILTER_VALUES_MAX]


def _table[T](pairs: Sequence[tuple[str, T]]) -> dict[str, T]:
    """Names folded once (case and accents), the first name of a fold winning."""
    table: dict[str, T] = {}
    for name, member in pairs:
        table.setdefault(normalize_search_text(name), member)
    return table


def resolve_tv(filters: SearchFilters, vocabulary: TvVocabulary) -> tuple[TvSearchFilters, int]:
    """The guide's filters a model's answer names, and how many of its values named nothing.

    Args:
        filters: What the model answered.
        vocabulary: The guide's own vocabulary.

    Returns:
        The filters, and the count of values set aside.
    """
    resolution = _Resolution()
    words = " ".join((filters.title_words or "").split())[:MEDIA_TV_SEARCH_MAX_CHARS].strip()
    # A guide without categories files every broadcast under « other »: a genre filter on it
    # would empty the page, behind a row of chips the page does not draw.
    genres = SEARCHABLE_TV_GENRES if vocabulary.genres_available else ()
    tv = TvSearchFilters(
        view=resolution.one(filters.view, _table([(view.value, view) for view in TvView])),
        day=resolution.one(
            filters.day, _table([(day.isoformat(), day) for day in vocabulary.days])
        ),
        genres=resolution.many(filters.genres, _table([(g.value, g) for g in genres])),
        slices=resolution.many(filters.moments, _table([(s.value, s) for s in TimeSlice])),
        channels=resolution.many(
            filters.channels, _table([(c.name, c) for c in vocabulary.channels]), bare=False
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
    resolution = _Resolution()
    cinema = CinemaSearchFilters(
        view=resolution.one(filters.view, _table([(str(v), v) for v in CINEMA_TAB_VIEWS])),
        genres=resolution.many(
            filters.genres, _table([(n, i) for i, n in vocabulary.genres]), bare=False
        ),
        origin=resolution.one(filters.origin, _table([(o.value, o) for o in CinemaOrigin])),
    )
    return cinema, resolution.unmatched


def moments_line() -> str:
    """The moments and their local start-time bounds, from the guide's own table."""
    return ", ".join(
        f"{moment.value} ({start:%H:%M}-{end:%H:%M})"
        for moment, (start, end) in SLICE_BOUNDS.items()
    )


def vocabulary_block(vocabulary: TvVocabulary | CinemaVocabulary) -> str:
    """The tab's own values, listed for the model below the marker."""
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
    text: str, tab: str, vocabulary: TvVocabulary | CinemaVocabulary, zone: ZoneInfo, now: datetime
) -> str:
    """The search's prompt, its vocabulary and the person's words filled."""
    today = tv_day_of(now, zone)
    return read_prompt_file(SEARCH_PROMPT).format(
        title_words_max_chars=MEDIA_TV_SEARCH_MAX_CHARS,
        moments=moments_line(),
        origins=origins_line(),
        tab=tab,
        today=f"{today.isoformat()} ({weekday_name(today)})",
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
        today=tv_day_of(now, zone),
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
        vocabulary: TvVocabulary | CinemaVocabulary = (
            await _tv_vocabulary(code, zone, now)
            if request.tab == "tv"
            else await _cinema_vocabulary(language)
        )
        prompt = render_search_prompt(request.text, request.tab, vocabulary, zone, now)

        async def filters(run: MediaAIRun) -> SearchAnswer:
            said = await ask_media_slot(run, prompt, SearchFilters)
            if isinstance(vocabulary, CinemaVocabulary):
                cinema, unmatched = resolve_cinema(said, vocabulary)
                return SearchAnswer(tab="cinema", cinema=cinema, unmatched=unmatched)
            tv, unmatched = resolve_tv(said, vocabulary)
            return SearchAnswer(tab="tv", tv=tv, unmatched=unmatched)

        return await click.ask(
            user_id=user_id, language=language, slot=MEDIA_CURATOR_LLM_TYPE, work=filters
        )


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

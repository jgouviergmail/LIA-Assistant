"""A search in plain words: the model names the page's OWN values, the code resolves them.

What must hold (lot H spec): every value resolves against the tab's vocabulary — the guide's
views, covered days, genres, moments and channels by their folded names; the cinema's views
(its own and the person's list) and TMDB's genres by name — and a value naming nothing is
counted, never echoed; the prompt lists exactly the code's vocabularies; a cinema TMDB cannot
read refuses before any model; one call per search, nothing kept.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import MEDIA_TV_FILTER_VALUES_MAX, MEDIA_TV_SEARCH_MAX_CHARS
from src.core.exceptions import BaseAPIException
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.ai import search
from src.domains.media.ai.answers import SearchFilters
from src.domains.media.ai.schemas import SearchChannel, SearchRequest, SearchTab
from src.domains.media.ai.search import (
    CINEMA_TAB_VIEWS,
    SEARCHABLE_TV_GENRES,
    CinemaVocabulary,
    TvVocabulary,
    moments_line,
    render_search_prompt,
    resolve_cinema,
    resolve_tv,
    vocabulary_block,
)
from src.domains.media.cinema_origins import CinemaOrigin, origins_line
from src.domains.media.cinema_service import CinemaUnavailable, Genre
from src.domains.media.schemas import GuideState, TvChannelResponse, TvChannelsResponse
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_windows import TimeSlice
from src.domains.media.views import CinemaView, TvView
from tests.unit.domains.media.ai.conftest import DoorDoubles, outcome_count

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
FRIDAY, SATURDAY = date(2026, 11, 27), date(2026, 11, 28)
TV = TvVocabulary(
    days=(FRIDAY, SATURDAY),
    channels=(
        SearchChannel(source_id="france2.fr", name="France 2"),
        SearchChannel(source_id="arte.fr", name="Arte"),
        SearchChannel(source_id="c8.fr", name="C8 Élite"),
        SearchChannel(source_id="canal.fr", name="Canal+ (FR)"),
    ),
    genres_available=True,
)
CINEMA = CinemaVocabulary(genres=((35, "Comédie"), (18, "Drame"), (28, "Action")))
PROMPT = (
    Path(__file__).resolve().parents[5]
    / "src"
    / "domains"
    / "agents"
    / "prompts"
    / "v1"
    / "media_search.txt"
)


class TestTheGuidesFilters:
    def test_each_value_resolves_to_the_guide_s_own(self) -> None:
        said = SearchFilters(
            view="Prime",
            day="2026-11-28",
            genres=["movie", "documentary"],
            moments=["evening"],
            channels=["arte", "c8 elite"],
            title_words="  Hitchcock  ",
        )

        tv, unmatched = resolve_tv(said, TV)

        assert tv.view is TvView.PRIME
        assert tv.day == SATURDAY
        assert tv.genres == [TvGenre.MOVIE, TvGenre.DOCUMENTARY]
        assert tv.slices == [TimeSlice.EVENING]
        # Channels by their folded names (case and accents), resolved to the guide's ids.
        assert [channel.source_id for channel in tv.channels] == ["arte.fr", "c8.fr"]
        assert tv.search == "Hitchcock"
        assert unmatched == 0

    def test_a_value_naming_nothing_is_counted_never_echoed(self) -> None:
        said = SearchFilters(
            view="tonight",
            day="2026-12-25",
            genres=["movie", "telenovela"],
            moments=["dawn"],
            channels=["Canal Imaginaire"],
        )

        tv, unmatched = resolve_tv(said, TV)

        assert (tv.view, tv.day, tv.slices, tv.channels) == (None, None, [], [])
        assert tv.genres == [TvGenre.MOVIE]
        assert unmatched == 5
        assert "telenovela" not in tv.model_dump_json()
        assert "Imaginaire" not in tv.model_dump_json()

    def test_a_value_named_twice_is_kept_once_and_a_genre_never_hides_a_channel(self) -> None:
        vocabulary = TvVocabulary(
            channels=(SearchChannel(source_id="music.fr", name="Music"),),
            genres_available=True,
        )
        said = SearchFilters(genres=["music", "Music"], channels=["music", "MUSIC"])

        tv, unmatched = resolve_tv(said, vocabulary)

        assert tv.genres == [TvGenre.MUSIC]
        assert [channel.source_id for channel in tv.channels] == ["music.fr"]
        assert unmatched == 0

    def test_lists_and_words_are_held_to_the_page_s_bounds(self) -> None:
        many = TvVocabulary(
            channels=tuple(
                SearchChannel(source_id=f"c{i}.fr", name=f"Channel {i}")
                for i in range(MEDIA_TV_FILTER_VALUES_MAX + 5)
            ),
        )
        said = SearchFilters(
            channels=[channel.name for channel in many.channels],
            title_words="word " * MEDIA_TV_SEARCH_MAX_CHARS,
        )

        tv, _unmatched = resolve_tv(said, many)

        assert len(tv.channels) == MEDIA_TV_FILTER_VALUES_MAX
        assert tv.search is not None and len(tv.search) <= MEDIA_TV_SEARCH_MAX_CHARS

    def test_empty_words_are_no_filter(self) -> None:
        tv, unmatched = resolve_tv(SearchFilters(view="  ", title_words="   "), TV)

        assert (tv.view, tv.search, unmatched) == (None, None, 0)

    def test_a_value_copied_with_its_listing_s_annotation_still_resolves(self) -> None:
        said = SearchFilters(
            view="prime = each channel's first programme of the evening",
            day="2026-11-28 (Saturday)",
            genres=["movie (a cinema film)"],
            moments=["evening (20:30-23:30)"],
            # A channel's own name may hold parentheses: it is read whole.
            channels=["Canal+ (FR)"],
        )

        tv, unmatched = resolve_tv(said, TV)

        assert (tv.view, tv.day, tv.genres, tv.slices) == (
            TvView.PRIME,
            SATURDAY,
            [TvGenre.MOVIE],
            [TimeSlice.EVENING],
        )
        assert [channel.source_id for channel in tv.channels] == ["canal.fr"]
        assert unmatched == 0

    def test_a_guide_without_categories_takes_no_genre_and_says_so(self) -> None:
        bare = TvVocabulary(days=(FRIDAY,), genres_available=False)

        tv, unmatched = resolve_tv(SearchFilters(genres=["documentary", "movie"]), bare)

        assert (tv.genres, unmatched) == ([], 2)
        assert "TV genres of this guide: none" in vocabulary_block(bare)

    def test_no_search_sets_a_genre_the_page_has_no_chip_for(self) -> None:
        tv, unmatched = resolve_tv(SearchFilters(genres=["adult"]), TV)

        assert (tv.genres, unmatched) == ([], 1)


class TestTheCinemasFilters:
    def test_views_and_genres_resolve_and_the_person_s_list_is_a_view(self) -> None:
        cinema, unmatched = resolve_cinema(
            SearchFilters(view="watchlist", genres=["comedie", "Action"]), CINEMA
        )

        assert cinema.view == "watchlist"
        assert cinema.genres == [35, 28]
        assert unmatched == 0

    def test_the_guide_s_own_filters_are_set_aside_uncounted(self) -> None:
        cinema, unmatched = resolve_cinema(
            SearchFilters(view="best_rated", day="2026-11-28", channels=["Arte"]), CINEMA
        )

        assert cinema.view is CinemaView.BEST_RATED
        assert unmatched == 0

    def test_a_genre_tmdb_does_not_name_is_counted(self) -> None:
        cinema, unmatched = resolve_cinema(SearchFilters(genres=["Western spaghetti"]), CINEMA)

        assert (cinema.genres, unmatched) == ([], 1)

    @pytest.mark.parametrize(
        ("answered", "origin"),
        [
            ("kr", CinemaOrigin.KR),
            ("KR", CinemaOrigin.KR),
            # Copied with what the listing says of it: the code alone is read.
            ("kr = South Korea", CinemaOrigin.KR),
            ("qc = Quebec: Canadian films in French", CinemaOrigin.QUEBEC),
            ("latin_america", CinemaOrigin.LATIN_AMERICA),
        ],
    )
    def test_an_origin_resolves_by_its_code(self, answered: str, origin: CinemaOrigin) -> None:
        cinema, unmatched = resolve_cinema(SearchFilters(origin=answered), CINEMA)

        assert (cinema.origin, unmatched) == (origin, 0)

    @pytest.mark.parametrize("answered", ["Korea", "South Korea", "mars", "fr, be"])
    def test_an_origin_nobody_declared_is_counted_never_guessed(self, answered: str) -> None:
        """A country of the world is no choice by being a country: only a declared code is."""
        cinema, unmatched = resolve_cinema(SearchFilters(origin=answered), CINEMA)

        assert (cinema.origin, unmatched) == (None, 1)

    @pytest.mark.parametrize("answered", [None, "", "  "])
    def test_no_origin_named_is_no_filter(self, answered: str | None) -> None:
        cinema, unmatched = resolve_cinema(SearchFilters(origin=answered), CINEMA)

        assert (cinema.origin, unmatched) == (None, 0)


class TestThePrompt:
    def test_it_names_exactly_the_code_s_vocabularies(self) -> None:
        text = PROMPT.read_text(encoding="utf-8")
        tv_views = re.search(r"The TV views: (.*)\n", text)
        tv_genres = re.search(r"The TV genres, where a guide gives them: (.*)\n", text)
        cinema_views = re.search(r"The cinema views: (.*)\n", text)
        assert tv_views and tv_genres and cinema_views

        def named(line: str) -> set[str]:
            """The value each listed item starts with (``live = …``, ``tv_movie (…)``)."""
            found: set[str] = set()
            for item in re.split(r"; |, ", line):
                value = re.match(r"[a-z_]+", item.strip())
                assert value, f"an item names no value: {item!r}"
                found.add(value.group(0))
            return found

        assert named(tv_views.group(1)) == {view.value for view in TvView}
        # The page's chips: every genre but adult content, which no chip and no search invites.
        assert named(tv_genres.group(1)) == {genre.value for genre in SEARCHABLE_TV_GENRES}
        assert TvGenre.ADULT not in SEARCHABLE_TV_GENRES
        assert named(cinema_views.group(1)) == {str(view) for view in CINEMA_TAB_VIEWS}

    def test_the_origins_are_the_cinema_s_own_vocabulary_never_a_list_of_the_file(self) -> None:
        """The file holds the placeholder; the code lists every origin it reads, and no other."""
        assert "The cinema origins: {origins}." in PROMPT.read_text(encoding="utf-8")
        prompt = render_search_prompt("des films coréens", "cinema", CINEMA, PARIS, NOW)
        listed = re.search(r"The cinema origins: (.*)\.\n", prompt)
        assert listed

        codes = [item.split(" = ")[0] for item in listed.group(1).split("; ")]
        assert codes == [origin.value for origin in CinemaOrigin]
        assert listed.group(1) == origins_line()

    def test_the_moments_are_the_guide_s_own_table(self) -> None:
        line = moments_line()

        assert line.startswith("morning (06:00-12:00)")
        assert [part.split(" ")[0] for part in line.split(", ")] == [m.value for m in TimeSlice]

    @pytest.mark.parametrize("vocabulary", [TV, CINEMA])
    def test_every_placeholder_is_filled(self, vocabulary: Any) -> None:
        prompt = render_search_prompt("des films ce soir", "tv", vocabulary, PARIS, NOW)

        assert re.search(r"(?<!\{)\{[a-z_]+\}(?!\})", prompt) is None
        assert "What the person typed:\ndes films ce soir" in prompt
        assert "Today: 2026-11-27 (Friday)" in prompt

    @pytest.mark.parametrize(
        ("wall", "today", "tonight"),
        [
            # « Today » is the person's calendar, « tonight » the evening still running
            # until 01:00, then the one ahead (production 2026-12-13, 02:09).
            (datetime(2026, 12, 13, 0, 30), "2026-12-13 (Sunday)", "2026-12-12"),
            (datetime(2026, 12, 13, 2, 9), "2026-12-13 (Sunday)", "2026-12-13"),
            (datetime(2026, 12, 12, 21, 0), "2026-12-12 (Saturday)", "2026-12-12"),
        ],
    )
    def test_today_is_the_calendar_and_tonight_the_evening_ahead(
        self, wall: datetime, today: str, tonight: str
    ) -> None:
        now = wall.replace(tzinfo=PARIS).astimezone(UTC)
        prompt = render_search_prompt("des films ce soir", "tv", TV, PARIS, now)

        assert f"Today: {today}" in prompt
        assert f"Tonight: {tonight}" in prompt.split("--- DYNAMIC CONTEXT")[1]

    def test_the_guide_s_vocabulary_is_listed_below_the_marker(self) -> None:
        prompt = render_search_prompt("x", "tv", TV, PARIS, NOW)
        dynamic = prompt.split("--- DYNAMIC CONTEXT")[1]

        assert "Covered days: 2026-11-27 (Friday), 2026-11-28 (Saturday)" in dynamic
        assert "Channels: France 2, Arte, C8 Élite" in dynamic


@asynccontextmanager
async def _a_snapshot() -> AsyncIterator[object]:
    yield object()


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    held: dict[str, Any] = {"prompts": [], "said": SearchFilters(view="prime", genres=["movie"])}

    async def active_guide(_db: object, code: str) -> None:
        return None

    async def read_channels(_db: object, code: str) -> TvChannelsResponse:
        return TvChannelsResponse(
            country=code,
            state=GuideState.READY,
            channels=[TvChannelResponse(source_id="arte.fr", name="Arte")],
        )

    async def read_genres(language: str) -> tuple[Genre, ...]:
        genres: tuple[Genre, ...] | Exception = held.get("genres", (Genre(id=35, name="Comédie"),))
        if isinstance(genres, Exception):
            raise genres
        return genres

    async def ask(run: Any, prompt: str, schema: type[Any]) -> Any:
        held["prompts"].append(prompt)
        return held["said"]

    monkeypatch.setattr(search, "guide_snapshot", _a_snapshot)
    monkeypatch.setattr(search, "active_guide", active_guide)
    monkeypatch.setattr(search, "read_channels", read_channels)
    monkeypatch.setattr(search, "read_genres", read_genres)
    monkeypatch.setattr(search, "ask_media_slot", ask)
    return held


async def _search(tab: SearchTab, text: str = "un film ce soir") -> Any:
    return await search.search_in_plain_words(
        SearchRequest(request_id=uuid4(), text=text, tab=tab),
        user_id=uuid.uuid4(),
        language="fr",
        code="FR",
        now=NOW,
    )


class TestASearch:
    async def test_the_guide_s_filters_come_back_resolved_and_nothing_is_kept(
        self, asked: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        answered = await _search("tv")

        assert answered.value.tab == "tv"
        assert answered.value.tv is not None and answered.value.tv.view is TvView.PRIME
        assert answered.value.cinema is None
        assert doubles.redis.values == {}
        assert "Channels: Arte" in asked["prompts"][0]

    async def test_the_cinema_s_filters_come_back_resolved(
        self, asked: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        asked["said"] = SearchFilters(view="upcoming", genres=["Comédie"])

        answered = await _search("cinema")

        assert answered.value.cinema is not None
        assert (answered.value.cinema.view, answered.value.cinema.genres) == (
            CinemaView.UPCOMING,
            [35],
        )

    @pytest.mark.parametrize(
        "failure", [CinemaUnavailable("no_key"), TmdbError("unavailable", 503)]
    )
    async def test_a_cinema_tmdb_cannot_read_refuses_before_any_model(
        self, asked: dict[str, Any], doubles: DoorDoubles, failure: Exception
    ) -> None:
        asked["genres"] = failure
        refusals, failures = outcome_count("search", "refused"), outcome_count("search", "failed")

        with pytest.raises(BaseAPIException) as refused:
            await _search("cinema")

        # TMDB's own refusal, never a model's failure (which would offer a Retry in vain).
        assert refused.value.status_code == 503
        assert outcome_count("search", "refused") == refusals + 1
        assert outcome_count("search", "failed") == failures
        assert asked["prompts"] == []
        doubles.ceilings.assert_not_called()


@pytest.mark.parametrize(("tab", "sections"), [("tv", ["guide"]), ("cinema", ["film"])])
async def test_a_paid_search_files_the_catalogue_it_was_read_against(
    asked: dict[str, Any],
    doubles: DoorDoubles,
    monkeypatch: pytest.MonkeyPatch,
    tab: SearchTab,
    sections: list[str],
) -> None:
    """The words are read against the tab's catalogue (the guide's channels, TMDB's genres)."""
    from src.domains.media.ai import door

    filed: list[dict[str, Any]] = []
    monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))
    if tab == "cinema":
        asked["said"] = SearchFilters(view="upcoming", genres=["Comédie"])

    await _search(tab)

    [row] = filed
    assert (row["surface"], list(row["opened"])) == ("media_ai", sections)


def test_stream_words_are_read_against_both_of_its_catalogues() -> None:
    assert search.TAB_SECTIONS == {
        "tv": ("guide",),
        "cinema": ("film",),
        "stream": ("film", "series"),
    }

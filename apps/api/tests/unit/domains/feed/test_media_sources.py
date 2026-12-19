"""The feed's TV, cinema and Stream (ADR-422): Media's own choices, a window, a cut said."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.sources import cinema, stream, tv
from src.domains.feed.sources.base import SourceContext, source_context
from src.domains.feed.sources.cinema import CinemaSource
from src.domains.feed.sources.media_place import MediaPlace
from src.domains.feed.sources.stream import StreamSource
from src.domains.feed.sources.tv import TvSource
from src.domains.media.cinema import Film
from src.domains.media.cinema_service import CinemaListing, Genre
from src.domains.media.models import MediaPreferences
from src.domains.media.schemas import (
    GuideState,
    TvBroadcastResponse,
    TvChannelResponse,
    TvChannelScheduleResponse,
    TvGuideResponse,
)
from src.domains.media.stream_models import StreamWork
from src.domains.media.tv_genres import TvGenre
from src.domains.media.views import CinemaView, TvView
from src.domains.media.works import WorkRef
from src.domains.users.models import User

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 14, 17, tzinfo=UTC)  # 18:00 in Paris
TODAY = date(2026, 12, 14)


def _context(now: datetime = NOW) -> SourceContext:
    user = User(email="feed@example.test", hashed_password="x", timezone=PARIS.key)
    return source_context(user, FeedPreferences(), now)


def _place(monkeypatch: pytest.MonkeyPatch, module: object, **choices: object) -> None:
    preferences = MediaPreferences(**choices) if choices else None

    async def place(ctx: SourceContext) -> MediaPlace:
        return MediaPlace(code="FR", zone=PARIS, preferences=preferences)

    monkeypatch.setattr(module, "media_place", place)


def _guide(
    state: GuideState, *schedules: TvChannelScheduleResponse, total: int | None = None
) -> TvGuideResponse:
    return TvGuideResponse(
        country="FR",
        zone=PARIS.key,
        view=TvView.PRIME,
        state=state,
        day=TODAY,
        days=[TODAY],
        window_start=NOW,
        window_end=NOW + timedelta(hours=6),
        now=NOW,
        channels=list(schedules),
        total_channels=len(schedules) if total is None else total,
        offset=0,
        limit=100,
        genres_available=True,
    )


def _schedule(channel: str, rank: int | None, *starts: int) -> TvChannelScheduleResponse:
    return TvChannelScheduleResponse(
        channel=TvChannelResponse(source_id=channel, name=channel.upper(), rank=rank),
        broadcasts=[
            TvBroadcastResponse(
                channel_id=channel,
                start_at=NOW + timedelta(hours=start),
                stop_at=NOW + timedelta(hours=start + 2),
                title=f"Programme {channel} {start}",
                genre=TvGenre.MOVIE,
            )
            for start in starts
        ],
    )


async def test_tv_is_offered_to_a_person_who_named_channels_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def media_on(capability: object) -> bool:
        return True

    monkeypatch.setattr(tv, "is_capability_enabled", media_on)
    _place(monkeypatch, tv)
    assert await TvSource().available(_context()) is False
    _place(monkeypatch, tv, favorite_channels=[])
    assert await TvSource().available(_context()) is False
    _place(monkeypatch, tv, favorite_channels=["arte"])
    assert await TvSource().available(_context()) is True


async def test_tv_reads_the_favourite_channels_in_the_favourite_genres_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _place(monkeypatch, tv, favorite_channels=["arte"], favorite_tv_genres=["movie", "unknown"])
    asked: list[tuple[frozenset[str], frozenset[TvGenre]]] = []
    airing = [_schedule("arte", None, 3)]

    async def prime(
        code: str, channels: frozenset[str], genres: frozenset[TvGenre], now: datetime
    ) -> TvGuideResponse:
        asked.append((channels, genres))
        return _guide(GuideState.READY, *airing)

    monkeypatch.setattr(tv, "_prime", prime)
    result = await TvSource().read(_context(), None)

    assert asked == [(frozenset({"arte"}), frozenset({TvGenre.MOVIE}))]
    assert [card.item_key for card in result.cards] == [
        f"arte:{(NOW + timedelta(hours=3)).isoformat()}"
    ]

    # The favourites air nothing still to end: nothing, never the guide's other channels.
    airing[:] = [_schedule("arte", None, -3)]
    asked.clear()
    over = await TvSource().read(_context(), None)
    assert asked == [(frozenset({"arte"}), frozenset({TvGenre.MOVIE}))]
    assert (over.status, over.cards) == ("empty", ())


async def test_tv_says_a_guide_being_prepared_and_a_page_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _place(monkeypatch, tv, favorite_channels=["tf1"])

    async def preparing(
        code: str, channels: object, genres: object, now: datetime
    ) -> TvGuideResponse:
        return _guide(GuideState.PREPARING)

    monkeypatch.setattr(tv, "_prime", preparing)
    waiting = await TvSource().read(_context(), None)
    # A guide whose first read runs is coming: « being prepared », unlike Stream's catalogue.
    assert (waiting.status, waiting.note) == ("empty", "preparing")

    async def cut(code: str, channels: object, genres: object, now: datetime) -> TvGuideResponse:
        return _guide(GuideState.READY, _schedule("tf1", 1, 2), total=300)

    monkeypatch.setattr(tv, "_prime", cut)
    partial = await TvSource().read(_context(), None)
    assert partial.total is None and partial.truncated


def _film(tmdb_id: int, days: int | None) -> Film:
    return Film(
        tmdb_id=tmdb_id,
        title=f"Film {tmdb_id}",
        release_date=TODAY + timedelta(days=days) if days is not None else None,
    )


async def test_cinema_keeps_the_films_released_today_and_within_the_coming_days(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _place(monkeypatch, cinema, favorite_cinema_genres=[18])
    asked: list[tuple[CinemaView, frozenset[int]]] = []

    async def view(
        which: CinemaView,
        *,
        country_code: str,
        language: str,
        genre_ids: frozenset[int],
        now: datetime,
    ) -> CinemaListing:
        asked.append((which, genre_ids))
        films = (
            (_film(1, 0), _film(9, -3))
            if which is CinemaView.THIS_WEEK
            else (_film(2, 3), _film(3, 40), _film(1, 0), _film(4, None))
        )
        return CinemaListing(
            view=which,
            country="FR",
            today=TODAY,
            week_start=TODAY,
            week_end=TODAY + timedelta(days=6),
            films=films,
            complete=True,
        )

    async def no_genres(language: str) -> tuple[Genre, ...]:
        return ()

    monkeypatch.setattr(cinema, "read_cinema_view", view)
    # Left undoubled, the genres' reference asked the instance itself: its database for
    # TMDB's availability, then TMDB — a unit test reading whatever machine runs it.
    monkeypatch.setattr(cinema, "read_genres", no_genres)
    kept = await CinemaSource().prepare(_context())

    assert asked == [
        (CinemaView.THIS_WEEK, frozenset({18})),
        (CinemaView.UPCOMING, frozenset({18})),
    ]
    result = await CinemaSource().read(_context(), kept)
    assert [card.item_key for card in result.cards] == ["film:1", "film:2"]
    # Past today, the film that came out leaves the feed.
    tomorrow = await CinemaSource().read(_context(NOW + timedelta(days=1)), kept)
    assert [card.item_key for card in tomorrow.cards] == ["film:2"]


async def test_a_film_card_names_its_genres_its_original_title_and_tells_its_whole_synopsis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _place(monkeypatch, cinema)
    synopsis = "A long synopsis. " * 40
    film = Film(
        tmdb_id=7,
        title="Le Voyage",
        original_title="The Journey",
        release_date=TODAY,
        overview=synopsis,
        genre_ids=(18, 53, 99, 10749),
        vote_average=7.4,
        vote_count=1234,
    )

    async def view(which: CinemaView, **_: object) -> CinemaListing:
        return CinemaListing(
            view=which,
            country="FR",
            today=TODAY,
            week_start=TODAY,
            week_end=TODAY + timedelta(days=6),
            films=(film,),
            complete=True,
        )

    async def genres(language: str) -> tuple[Genre, ...]:
        return (
            Genre(id=18, name="Drame"),
            Genre(id=53, name="Thriller"),
            Genre(id=99, name="Documentaire"),
        )

    monkeypatch.setattr(cinema, "read_cinema_view", view)
    monkeypatch.setattr(cinema, "read_genres", genres)
    card = (await CinemaSource().read(_context(), await CinemaSource().prepare(_context()))).cards[
        0
    ]

    values = card.facts[0].values
    # The genres TMDB names, in its order, an unnamed one left out; the original title.
    assert values["genres"] == ["Drame", "Thriller", "Documentaire"]
    assert (values["original_title"], values["votes"], values["rating"]) == (
        "The Journey",
        1234,
        7.4,
    )
    # Room beside the poster: the whole synopsis, never cut to an excerpt.
    assert card.excerpt == synopsis.strip()


async def test_stream_says_a_catalogue_being_prepared_and_keeps_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _place(monkeypatch, stream)

    async def redis() -> object:
        return object()

    async def nothing(redis: object, *, country: str, language: str) -> None:
        return None

    building = True

    async def preparing(*, country: str, language: str) -> bool:
        return building

    monkeypatch.setattr(stream, "get_redis_cache", redis)
    monkeypatch.setattr(stream, "read_snapshot", nothing)
    monkeypatch.setattr(stream, "catalogue_preparing", preparing)
    waiting = await StreamSource().read(_context(), None)
    assert (waiting.status, waiting.note) == ("empty", "preparing")
    # No build under way: « being prepared » would be a promise nobody keeps.
    building = False
    unread = await StreamSource().read(_context(), None)
    assert (unread.status, unread.note) == ("unavailable", None)

    async def snapshot(redis: object, *, country: str, language: str) -> object:
        return SimpleNamespace(coverage="supported")

    def work(tmdb_id: int, days_ago: int) -> StreamWork:
        return StreamWork(
            ref=WorkRef(kind="movie", tmdb_id=tmdb_id),
            title=f"Film {tmdb_id}",
            release_date=TODAY - timedelta(days=days_ago),
        )

    views: list[str] = []

    def candidates(
        snap: object, kind: str, preferences: object, *, view: str, today: date
    ) -> list[StreamWork]:
        views.append(view)
        return [work(1, 3), work(2, 30)] if kind == "movie" else []

    monkeypatch.setattr(stream, "read_snapshot", snapshot)
    monkeypatch.setattr(stream, "stream_candidates", candidates)
    result = await StreamSource().read(_context(), None)

    assert set(views) == {"recent"}
    assert [card.item_key for card in result.cards] == ["movie:1"]  # 30 days ago: out of the window


async def test_an_update_reads_the_tv_guide_as_medias_page_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The first of the two pages visited prepares the guide (owner 2026-12-14).
    read: list[str] = []

    async def note_read_and_refresh(code: str) -> None:
        read.append(code)

    monkeypatch.setattr(tv, "note_read_and_refresh", note_read_and_refresh)
    _place(monkeypatch, tv, favorite_channels=["tf1"])
    assert await TvSource().prepare(_context()) is None
    assert read == ["FR"]

    # No channel named: the feed reads no guide, so it records no read.
    _place(monkeypatch, tv)
    await TvSource().prepare(_context())
    assert read == ["FR"]


async def test_an_update_asks_media_for_the_stream_catalogue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[str, str]] = []

    async def prepare_catalogue(*, country: str, language: str) -> str:
        asked.append((country, language))
        return "preparing"

    monkeypatch.setattr(stream, "prepare_catalogue", prepare_catalogue)
    _place(monkeypatch, stream)
    context = _context()
    assert await StreamSource().prepare(context) is None
    assert asked == [("FR", context.language)]

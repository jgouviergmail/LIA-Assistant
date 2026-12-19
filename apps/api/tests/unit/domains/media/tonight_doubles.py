"""Doubles of what tonight's picks read (Media, lots H and I): a guide, the cinema's best rated.

Shared by the picks' own tests, the AI's « tonight for me » and the home card: one set of
builders, and one installer replacing the section's doors where ``domains/media/tonight.py``
reads them — so the three suites describe the same evening. Every read the installer doubles
calls ``on_read`` first, so a suite can check what must hold when the section is read (the
home card: its session on the person's choices already closed).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import MEDIA_CINEMA_BEST_RATED_MIN_VOTES
from src.domains.media import person_tonight, tonight
from src.domains.media.cinema import Film
from src.domains.media.cinema_service import CinemaListing, Genre
from src.domains.media.schemas import (
    GuideState,
    TvBroadcastResponse,
    TvChannelResponse,
    TvChannelScheduleResponse,
    TvFilmMatchResponse,
    TvGuideResponse,
)
from src.domains.media.stream_preferences import StreamPreferenceValues
from src.domains.media.stream_tonight import StreamTonight
from src.domains.media.tv_genres import TvGenre
from src.domains.media.views import CinemaView, TvView
from src.domains.media.works import WorkRef

PARIS = ZoneInfo("Europe/Paris")
DAY = date(2026, 11, 27)
#: Seven in the evening in Paris: tonight's prime time is still to come.
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
#: The fewest votes a rating needs to count (the cinema's own minimum).
ENOUGH = MEDIA_CINEMA_BEST_RATED_MIN_VOTES


def channel(source_id: str, rank: int | None) -> TvChannelResponse:
    """A channel of the guide, named after its source id."""
    return TvChannelResponse(source_id=source_id, name=source_id.split(".")[0].upper(), rank=rank)


def broadcast(
    channel_id: str,
    *,
    title: str = "Programme",
    starts: int = 20,
    rating: float | None = None,
    votes: int = 0,
    day: int = 27,
    hours: int = 2,
) -> TvBroadcastResponse:
    """A broadcast starting at ``starts``:10 UTC on November ``day``, a matched film when rated."""
    start = datetime(2026, 11, day, starts, 10, tzinfo=UTC)
    film = (
        TvFilmMatchResponse(
            tmdb_id=hash(title) % 10_000 + 1,
            title=title,
            year=2001,
            vote_average=rating,
            vote_count=votes,
        )
        if rating is not None
        else None
    )
    return TvBroadcastResponse(
        channel_id=channel_id,
        start_at=start,
        stop_at=start + timedelta(hours=hours),
        title=title,
        genre=TvGenre.MOVIE if film else TvGenre.SERIES,
        film=film,
    )


#: A guide covering tonight's whole evening: the next TV day is covered too.
COVERING = (DAY, DAY + timedelta(days=1))


def guide(
    rows: Sequence[tuple[TvChannelResponse, list[TvBroadcastResponse]]],
    *,
    state: GuideState = GuideState.READY,
    day: date = DAY,
    days: Sequence[date] = COVERING,
) -> TvGuideResponse:
    """A read of tonight's prime view holding ``rows``, in the guide's order."""
    return TvGuideResponse(
        country="FR",
        zone="Europe/Paris",
        view=TvView.PRIME,
        state=state,
        day=day,
        days=list(days),
        window_start=NOW,
        window_end=NOW + timedelta(hours=8),
        now=NOW,
        channels=[TvChannelScheduleResponse(channel=c, broadcasts=b) for c, b in rows],
        total_channels=len(rows),
        offset=0,
        limit=100,
        genres_available=True,
    )


def film(tmdb_id: int = 9, rating: float = 8.1) -> Film:
    """A film showing at the cinema, a drama."""
    return Film(
        tmdb_id=tmdb_id,
        title="Le Film",
        genre_ids=(18,),
        vote_average=rating,
        vote_count=900,
        overview="A long and patient story.",
    )


def listing(*films: Film) -> CinemaListing:
    """The cinema's best-rated view holding ``films``."""
    return CinemaListing(
        view=CinemaView.BEST_RATED,
        country="FR",
        today=DAY,
        week_start=DAY,
        week_end=DAY,
        films=tuple(films),
        complete=True,
    )


TF1, F2, ARTE, LOCAL = (
    channel("tf1.fr", 1),
    channel("france2.fr", 2),
    channel("arte.fr", 7),
    channel("local.fr", None),
)


@asynccontextmanager
async def a_snapshot() -> AsyncIterator[object]:
    """A guide snapshot that is never read: the read itself is doubled."""
    yield object()


def install_tonight_reads(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Double the doors tonight's picks read; what they answer is the returned dict's.

    ``favorites`` answers a read naming channels, ``main`` one naming none; ``cinema`` is the
    best-rated listing (or an exception it raises); ``genres`` the TMDB genres; every guide
    query read is appended to ``queries``; ``on_read`` (when set) is called before each read.
    """
    held: dict[str, Any] = {
        "favorites": guide([]),
        "main": guide([(TF1, [broadcast("tf1.fr", title="Show")])]),
        "cinema": listing(film()),
        "genres": (Genre(id=18, name="Drame"),),
        "queries": [],
        "on_read": None,
        "stream": StreamTonight(),
        "stream_asked": [],
    }

    def reading() -> None:
        check: Callable[[], None] | None = held["on_read"]
        if check is not None:
            check()

    async def read_guide(_db: object, query: Any, *, now: datetime) -> TvGuideResponse:
        reading()
        held["queries"].append(query)
        answer: TvGuideResponse = held["favorites"] if query.channels else held["main"]
        return answer

    async def read_cinema_view(view: CinemaView, **asked: Any) -> CinemaListing:
        reading()
        assert view is CinemaView.BEST_RATED
        cinema: CinemaListing | Exception = held["cinema"]
        if isinstance(cinema, Exception):
            raise cinema
        return cinema

    async def read_genres(language: str) -> tuple[Genre, ...]:
        reading()
        genres: tuple[Genre, ...] | Exception = held["genres"]
        if isinstance(genres, Exception):
            raise genres
        return genres

    monkeypatch.setattr(tonight, "guide_snapshot", a_snapshot)
    monkeypatch.setattr(tonight, "read_guide", read_guide)
    monkeypatch.setattr(tonight, "read_cinema_view", read_cinema_view)
    monkeypatch.setattr(tonight, "read_genres", read_genres)

    async def read_stream_tonight(
        *,
        code: str,
        language: str,
        now: datetime,
        today: date,
        kept_refs: Sequence[WorkRef],
        preferences: StreamPreferenceValues,
    ) -> StreamTonight:
        reading()
        held["stream_asked"].append((code, language, tuple(kept_refs), preferences))
        answer: StreamTonight = held["stream"]
        return answer

    monkeypatch.setattr(tonight, "read_stream_tonight", read_stream_tonight)
    return held


def install_person_reads(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Double what « tonight for ONE person » reads on top of the section's own doors.

    ``enabled`` answers the operator's switch, ``preferences`` the person's stored choices,
    ``kept`` the titles they keep; ``sessions`` records the session those are read on — and
    every later read of the section checks that it was closed first (ADR-304).
    """
    held = install_tonight_reads(monkeypatch)
    held.update({"enabled": True, "preferences": None, "kept": [], "sessions": []})

    def choices_closed() -> None:
        # The person's choices were read on a session closed before the section is read.
        assert held["sessions"] == ["open", "closed"]

    held["on_read"] = choices_closed

    async def enabled(_capability: object) -> bool:
        return bool(held["enabled"])

    @asynccontextmanager
    async def a_session() -> AsyncIterator[object]:
        held["sessions"].append("open")
        yield object()
        held["sessions"].append("closed")

    async def load_preferences(_db: object, _user_id: object) -> object:
        return held["preferences"]

    async def kept_work_refs(_db: object, _user_id: object) -> list[WorkRef]:
        kept: list[WorkRef] = held["kept"]
        return kept

    monkeypatch.setattr(person_tonight, "is_capability_enabled", enabled)
    monkeypatch.setattr(person_tonight, "get_db_context", a_session)
    monkeypatch.setattr(person_tonight, "load_preferences", load_preferences)
    monkeypatch.setattr(person_tonight, "kept_work_refs", kept_work_refs)
    monkeypatch.setattr(person_tonight, "now_utc", lambda: NOW)
    return held

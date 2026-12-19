"""The Media routes: guarded, bound to the caller, saying why a list is empty, never lying.

The doors behind the routes (the guide's SQL, the cinema, the proxy, the preferences)
are proved in their own suites; here they are recorders, and what is pinned is the
HTTP contract: the switch, the limiters, the parameters a door receives, the statuses.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.config import settings
from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_WATCHLIST_MAX,
    SERVICE_NOT_SET_UP_ERROR_CODE,
)
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media import router as router_module
from src.domains.media.cinema import Film, FilmDetail
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import CinemaUnavailable, FilmSearch
from src.domains.media.images import ImageRefused, MediaImage
from src.domains.media.models import MediaPreferences, MediaWatchlistItem
from src.domains.media.router import router
from src.domains.media.schemas import (
    CinemaPageResponse,
    CinemaState,
    GuideState,
    MediaCountryResponse,
    MediaPreferencesResponse,
    MediaPreferencesUpdate,
    TvAiringResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    TvChannelsResponse,
    TvGuideResponse,
)
from src.domains.media.tv_airings import FilmAirings, GuideAirings
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_guide import GuideQuery
from src.domains.media.tv_windows import TimeSlice
from src.domains.media.views import CinemaView, TvView
from src.domains.media.watchlist import WatchlistFull
from src.domains.media.works import WorkKind
from tests._routes import capabilities_closing, served_routes

pytestmark = pytest.mark.unit

USER_ID = uuid.UUID("00000000-0000-4000-8000-0000000000e1")
NOW = datetime(2026, 11, 26, 20, 30, tzinfo=UTC)
#: The routes check what they are asked against the real clock.
TOMORROW = (datetime.now(UTC) + timedelta(days=1)).date()
SOON = (datetime.now(UTC) + timedelta(hours=2)).replace(microsecond=0)


def _guide(query: GuideQuery, state: GuideState = GuideState.READY) -> TvGuideResponse:
    return TvGuideResponse(
        country=query.country,
        view=query.view,
        state=state,
        day=date(2026, 11, 26),
        days=[date(2026, 11, 26)],
        window_start=NOW,
        window_end=NOW,
        now=NOW,
        channels=[],
        total_channels=0,
        offset=query.offset,
        limit=query.limit,
        genres_available=True,
    )


def _preferences() -> MediaPreferencesResponse:
    return MediaPreferencesResponse(
        country="FR",
        tv_view=TvView.PRIME,
        cinema_view=CinemaView.ALL,
        countries=[MediaCountryResponse(code="FR", zone="Europe/Paris")],
        airing_alert_lead_hours=settings.media_airing_alert_lead_hours,
        airing_alert_lead_hours_min=1,
        airing_alert_start_hour=settings.media_airing_alert_start_hour,
        airing_alert_end_hour=settings.media_airing_alert_end_hour,
    )


class Doors:
    """Stands for the doors behind the routes: answers as set, records what it was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.nothing_serves = False
        self.preferences: MediaPreferences | None = None
        self.cinema: Exception | CinemaPageResponse | None = None
        self.film: Exception | None = None
        self.image: Exception | MediaImage = MediaImage(b"\xff\xd8\xff\x00", "image/jpeg")


@pytest.fixture
def doors(monkeypatch: pytest.MonkeyPatch) -> Doors:
    recorded = Doors()

    @asynccontextmanager
    async def get_db_context() -> AsyncIterator[None]:
        yield None

    async def note_guide_read(code: str) -> bool:
        recorded.calls.append(("note", code))
        return recorded.nothing_serves

    async def refresh_tv_source(code: str) -> None:
        recorded.calls.append(("refresh", code))

    async def load_preferences(_db: object, user_id: uuid.UUID) -> MediaPreferences | None:
        recorded.calls.append(("load", user_id))
        return recorded.preferences

    async def read_guide(_db: object, query: GuideQuery, *, now: datetime) -> TvGuideResponse:
        recorded.calls.append(("guide", query))
        assert now.tzinfo is not None
        return _guide(query)

    async def read_channels(_db: object, code: str) -> TvChannelsResponse:
        recorded.calls.append(("channels", code))
        return TvChannelsResponse(country=code, state=GuideState.PREPARING, channels=[])

    async def read_broadcast(_db: object, code: str, channel: str, start: datetime) -> None:
        recorded.calls.append(("broadcast", (code, channel, start)))
        return None

    async def read_cinema_page(view: CinemaView, **asked: Any) -> CinemaPageResponse:
        recorded.calls.append(("cinema", (view, asked)))
        if isinstance(recorded.cinema, Exception):
            raise recorded.cinema
        return recorded.cinema or CinemaPageResponse(
            country=asked["country_code"], view=view, state=CinemaState.READY
        )

    async def read_film_detail(tmdb_id: int, **asked: Any) -> None:
        recorded.calls.append(("film", (tmdb_id, asked)))
        if recorded.film is not None:
            raise recorded.film
        return None

    async def read_genres(language: str) -> tuple[()]:
        recorded.calls.append(("genres", language))
        if recorded.film is not None:
            raise recorded.film
        return ()

    async def read_media_image(reference: str, variant: str | None = None) -> MediaImage:
        recorded.calls.append(("image", reference if variant is None else (reference, variant)))
        if isinstance(recorded.image, Exception):
            raise recorded.image
        return recorded.image

    async def update_preferences(
        _db: object,
        user_id: uuid.UUID,
        language: str,
        change: MediaPreferencesUpdate,
        *,
        known_stream_genres: Mapping[WorkKind, frozenset[int]] | None = None,
    ) -> MediaPreferencesResponse:
        recorded.calls.append(("update", change))
        return _preferences()

    async def read_preferences(
        _db: object, user_id: uuid.UUID, language: str
    ) -> MediaPreferencesResponse:
        recorded.calls.append(("preferences", user_id))
        return _preferences()

    for name, double in {
        "get_db_context": get_db_context,
        "guide_snapshot": get_db_context,
        "note_guide_read": note_guide_read,
        "refresh_tv_source": refresh_tv_source,
        "load_preferences": load_preferences,
        "read_guide": read_guide,
        "read_channels": read_channels,
        "read_broadcast": read_broadcast,
        "read_cinema_page": read_cinema_page,
        "read_film_detail": read_film_detail,
        "read_genres": read_genres,
        "read_media_image": read_media_image,
        "update_preferences": update_preferences,
        "read_preferences": read_preferences,
    }.items():
        monkeypatch.setattr(router_module, name, double)
    return recorded


def app_for(*, guarded: bool) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_active_session_for_stream] = lambda: SimpleNamespace(
        id=USER_ID, language="fr"
    )
    app.dependency_overrides[router_module.rate_limit_reads] = lambda: None
    app.dependency_overrides[router_module.rate_limit_images] = lambda: None
    if not guarded:
        guard = router_module._ABILITY[0].dependency
        assert guard is not None
        app.dependency_overrides[guard] = lambda: None
    return app


@pytest.fixture
def client(doors: Doors) -> TestClient:
    return TestClient(app_for(guarded=False))


_RECORDS = frozenset(
    {
        "/media/preferences",
        "/media/watchlist",
        "/media/watchlist/ids",
        "/media/watchlist/works",
        "/media/watchlist/works/ids",
    }
)
#: Where the doubled guide's days end.
COVERED_UNTIL = datetime(2026, 12, 3, 23, 0, tzinfo=UTC)


def _calls(doors: Doors, kind: str) -> list[Any]:
    return [value for name, value in doors.calls if name == kind]


class TestTheSwitch:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/media/tv/guide"),
            ("get", "/media/tv/channels"),
            ("get", "/media/tv/broadcast?channel=TF1.fr&start=2026-11-26T20:05:00Z"),
            ("get", "/media/cinema"),
            ("get", "/media/cinema/search?q=Moon"),
            ("get", "/media/cinema/films/1"),
            ("get", "/media/cinema/genres"),
            ("get", "/media/images/tmdb-w342-a1.jpg"),
            ("patch", "/media/preferences"),
            ("get", "/media/cinema/films/1/airings"),
            ("get", "/media/works/movie/1/makers"),
            ("put", "/media/watchlist/1"),
            ("delete", "/media/watchlist/1"),
        ],
    )
    def test_switched_off_the_ability_is_refused(
        self, doors: Doors, monkeypatch: pytest.MonkeyPatch, method: str, path: str
    ) -> None:
        async def off(capability: object) -> bool:
            return False

        monkeypatch.setattr("src.domains.feature_switches.guard.is_capability_enabled", off)
        client = TestClient(app_for(guarded=True))
        response = client.request(method, path, json={} if method == "patch" else None)
        assert response.status_code == 403
        assert response.json()["detail"]["capability"] == "media"
        assert doors.calls == []

    def test_switched_off_ones_own_choices_stay_readable(
        self, doors: Doors, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def off(capability: object) -> bool:
            return False

        monkeypatch.setattr("src.domains.feature_switches.guard.is_capability_enabled", off)
        response = TestClient(app_for(guarded=True)).get("/media/preferences")
        assert response.status_code == 200
        assert _calls(doors, "preferences") == [USER_ID]

    def test_every_route_is_limited_and_all_but_the_record_guarded(self) -> None:
        for route in served_routes(router):
            dependencies = {getattr(depend, "dependency", None) for depend in route.dependencies}
            path, methods = route.path or "", route.methods or set()
            # A person's own records stay readable whatever the switch (ADR-280).
            record = "GET" in methods and path in _RECORDS
            assert capabilities_closing(route) == (frozenset() if record else {"media"}), path
            limiter = (
                router_module.rate_limit_images
                if path.startswith("/media/images")
                else router_module.rate_limit_reads
            )
            assert limiter in dependencies, path


class TestTheGuide:
    def test_the_parameters_reach_the_door_whole(self, client: TestClient, doors: Doors) -> None:
        response = client.get(
            "/media/tv/guide",
            params=[
                ("country", "gb"),
                ("view", "grid"),
                ("day", TOMORROW.isoformat()),
                ("channels", "BBC.One.EastHD.uk"),
                ("channels", "ITV1.HD.uk"),
                ("genres", "movie"),
                ("slices", "evening"),
                ("q", "news"),
                ("offset", "20"),
                ("limit", "10"),
            ],
        )
        assert response.status_code == 200
        [query] = _calls(doors, "guide")
        assert query == GuideQuery(
            country="GB",
            view=TvView.GRID,
            day=TOMORROW,
            channels=frozenset({"BBC.One.EastHD.uk", "ITV1.HD.uk"}),
            genres=frozenset({TvGenre.MOVIE}),
            slices=frozenset({TimeSlice.EVENING}),
            search="news",
            offset=20,
            limit=10,
        )

    def test_the_person_s_country_and_view_are_the_defaults(
        self, client: TestClient, doors: Doors
    ) -> None:
        doors.preferences = MediaPreferences(
            user_id=USER_ID,
            country="IT",
            tv_view=TvView.LIVE,
            cinema_view=CinemaView.GEMS,
            favorite_channels=[],
        )
        assert client.get("/media/tv/guide").status_code == 200
        [query] = _calls(doors, "guide")
        assert (query.country, query.view) == ("IT", TvView.LIVE)

    def test_a_first_read_starts_one_refresh(self, client: TestClient, doors: Doors) -> None:
        doors.nothing_serves = True
        client.get("/media/tv/guide?country=FR")
        assert _calls(doors, "note") == ["FR"]
        assert _calls(doors, "refresh") == ["FR"]

        doors.calls.clear()
        doors.nothing_serves = False
        client.get("/media/tv/channels?country=FR")
        assert (_calls(doors, "note"), _calls(doors, "refresh")) == (["FR"], [])

    def test_a_country_nobody_serves_is_never_refreshed(
        self, client: TestClient, doors: Doors
    ) -> None:
        doors.nothing_serves = True
        assert client.get("/media/tv/guide?country=ZZ").status_code == 200
        assert (_calls(doors, "note"), _calls(doors, "refresh")) == ([], [])

    @pytest.mark.parametrize(
        "query",
        [
            "country=FRA",
            "country=1",
            "limit=0",
            "limit=101",
            "offset=-1",
            "offset=10001",
            "day=9999-12-31",
            "day=0001-01-01",
            "view=tonight",
            f"q={'x' * 101}",
        ],
    )
    def test_a_malformed_request_is_refused_before_any_read(
        self, client: TestClient, doors: Doors, query: str
    ) -> None:
        assert client.get(f"/media/tv/guide?{query}").status_code == 422
        assert _calls(doors, "guide") == []

    def test_an_unknown_broadcast_is_404(self, client: TestClient, doors: Doors) -> None:
        paris = SOON.astimezone(timezone(timedelta(hours=1)))
        response = client.get(
            "/media/tv/broadcast",
            params={"country": "FR", "channel": "TF1.fr", "start": paris.isoformat()},
        )
        assert response.status_code == 404
        [(code, channel, start)] = _calls(doors, "broadcast")
        assert (code, channel, start) == ("FR", "TF1.fr", SOON)

    @pytest.mark.parametrize(
        "start",
        [
            # No offset: which hour is it? Never the server's own zone.
            "2026-11-26T21:05:00",
            "0001-01-01T00:00:00+14:00",
            "9999-12-31T23:59:59-12:00",
        ],
    )
    def test_a_start_the_guide_cannot_hold_is_refused(
        self, client: TestClient, doors: Doors, start: str
    ) -> None:
        response = client.get("/media/tv/broadcast", params={"channel": "TF1.fr", "start": start})
        assert response.status_code == 422
        assert _calls(doors, "broadcast") == []


class TestCinemaTitleSearch:
    @pytest.mark.parametrize("total", [0, 1, 45])
    def test_search_projects_films_and_states_the_cut(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch, total: int
    ) -> None:
        calls: list[tuple[str, str, str]] = []

        async def search(query: str, *, country_code: str, language: str) -> FilmSearch:
            calls.append((query, country_code, language))
            films = (Film(tmdb_id=42, title="Moon", genre_ids=(99,)),) if total else ()
            return FilmSearch(films=films, total=total)

        monkeypatch.setattr(router_module, "search_films", search, raising=False)
        response = client.get("/media/cinema/search", params={"q": "  Moon  ", "country": "gb"})
        assert response.status_code == 200
        body = response.json()
        assert calls == [("Moon", "GB", "fr")]
        assert body["country"] == "GB"
        assert body["total"] == total
        assert body["truncated"] is (total > 1)
        assert [film["tmdb_id"] for film in body["items"]] == ([42] if total else [])
        if total:
            assert body["items"][0]["genre_ids"] == [99]

    @pytest.mark.parametrize("query", ["", "   ", "x" * (MEDIA_FILM_SEARCH_MAX_CHARS + 1)])
    def test_invalid_queries_never_reach_the_provider(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch, query: str
    ) -> None:
        async def forbidden(*args: object, **kwargs: object) -> FilmSearch:
            pytest.fail("Invalid query reached the provider")

        monkeypatch.setattr(router_module, "search_films", forbidden, raising=False)
        assert client.get("/media/cinema/search", params={"q": query}).status_code == 422

    @pytest.mark.parametrize(
        "failure", [CinemaUnavailable("not_configured"), TmdbError("failed", 503)]
    )
    def test_unavailable_search_is_not_empty_success(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch, failure: Exception
    ) -> None:
        async def failed(*args: object, **kwargs: object) -> FilmSearch:
            raise failure

        monkeypatch.setattr(router_module, "search_films", failed, raising=False)
        assert client.get("/media/cinema/search?q=Moon").status_code == 503


class TestTheCinema:
    def test_an_unavailable_cinema_says_so_on_a_200(self, client: TestClient, doors: Doors) -> None:
        doors.cinema = CinemaPageResponse(
            country="FR",
            view=CinemaView.ALL,
            state=CinemaState.UNAVAILABLE,
            unavailable_reason="platform_key_missing",
        )
        response = client.get("/media/cinema?country=FR")
        assert response.status_code == 200
        assert (response.json()["state"], response.json()["unavailable_reason"]) == (
            "unavailable",
            "platform_key_missing",
        )

    def test_the_page_and_the_person_s_language_reach_the_door(
        self, client: TestClient, doors: Doors
    ) -> None:
        client.get("/media/cinema?country=fr&view=gems&genres=18&genres=35&offset=40&limit=20")
        [(view, asked)] = _calls(doors, "cinema")
        assert view is CinemaView.GEMS
        assert asked == {
            "country_code": "FR",
            "language": "fr",
            "genre_ids": frozenset({18, 35}),
            "origin": None,
            "offset": 40,
            "limit": 20,
        }

    @pytest.mark.parametrize("origin", list(CinemaOrigin))
    def test_an_origin_asked_reaches_the_door(
        self, client: TestClient, doors: Doors, origin: CinemaOrigin
    ) -> None:
        assert client.get(f"/media/cinema?country=fr&origin={origin.value}").status_code == 200
        [(_view, asked)] = _calls(doors, "cinema")
        assert asked["origin"] is origin

    @pytest.mark.parametrize("origin", ["mars", "FR", "", "us,fr"])
    def test_an_origin_nobody_declared_is_refused_before_the_door(
        self, client: TestClient, doors: Doors, origin: str
    ) -> None:
        """A closed vocabulary: a country of the world is not a choice by being a country."""
        assert client.get(f"/media/cinema?country=fr&origin={origin}").status_code == 422
        assert _calls(doors, "cinema") == []

    @pytest.mark.parametrize(
        "path", ["/media/cinema", "/media/cinema/films/7", "/media/cinema/genres"]
    )
    def test_a_tmdb_failure_is_an_error_never_an_empty_list(
        self, client: TestClient, doors: Doors, path: str
    ) -> None:
        doors.cinema = doors.film = TmdbError("unavailable", 503)
        response = client.get(f"{path}?country=FR" if "genres" not in path else path)
        assert response.status_code == 503

    def test_a_film_tmdb_does_not_know_is_404(self, client: TestClient, doors: Doors) -> None:
        assert client.get("/media/cinema/films/7?country=FR").status_code == 404

    @pytest.mark.parametrize("path", ["/media/cinema/films/7?country=FR", "/media/cinema/genres"])
    def test_a_cinema_not_set_up_here_says_so_by_its_code(
        self, client: TestClient, doors: Doors, path: str
    ) -> None:
        """No TMDB on this instance: a coded refusal, which a page tells from TMDB not answering.

        The settings offered a Retry that could never succeed when this was a prose 503.
        """
        doors.film = CinemaUnavailable("disabled_by_admin")
        response = client.get(path)
        assert response.status_code == 503
        assert response.json()["detail"] == {
            "code": SERVICE_NOT_SET_UP_ERROR_CODE,
            "service": "tmdb",
            "reason": "disabled_by_admin",
        }

    def test_tmdb_not_answering_is_not_a_cinema_not_set_up(
        self, client: TestClient, doors: Doors
    ) -> None:
        doors.film = TmdbError("unavailable", 503)
        response = client.get("/media/cinema/genres")
        assert response.status_code == 503
        assert not isinstance(response.json()["detail"], dict)

    def test_an_offset_past_any_listing_is_refused(self, client: TestClient, doors: Doors) -> None:
        assert client.get("/media/cinema?offset=10001").status_code == 422
        assert _calls(doors, "cinema") == []

    @pytest.mark.parametrize("path", ["/media/cinema/films/0", f"/media/cinema/films/{2**31}"])
    def test_an_impossible_film_id_is_refused(
        self, client: TestClient, doors: Doors, path: str
    ) -> None:
        assert client.get(path).status_code == 422
        assert _calls(doors, "film") == []

    def test_an_undeclared_country_has_no_cinema(self, client: TestClient, doors: Doors) -> None:
        assert client.get("/media/cinema?country=ZZ").status_code == 404
        assert _calls(doors, "cinema") == []


class TestTheImages:
    def test_an_image_is_typed_cached_privately_and_isolation_safe(
        self, client: TestClient, doors: Doors
    ) -> None:
        response = client.get("/media/images/tmdb-w342-a1.jpg")
        assert response.status_code == 200
        assert response.content == b"\xff\xd8\xff\x00"
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"].startswith("private, max-age=")
        assert response.headers["cross-origin-resource-policy"] == "cross-origin"
        assert response.headers["x-content-type-options"] == "nosniff"

    def test_a_named_frame_reaches_the_image_door(self, client: TestClient, doors: Doors) -> None:
        assert client.get("/media/images/tmdb-w342-a1.jpg?variant=row").status_code == 200
        assert _calls(doors, "image") == [("tmdb-w342-a1.jpg", "row")]

    def test_a_frame_nobody_declared_is_refused_before_any_fetch(
        self, client: TestClient, doors: Doors
    ) -> None:
        assert client.get("/media/images/tmdb-w342-a1.jpg?variant=poster").status_code == 422
        assert _calls(doors, "image") == []

    @pytest.mark.parametrize(
        ("reason", "status"),
        [
            ("refused", 404),
            ("not_found", 404),
            ("too_large", 503),
            ("not_an_image", 503),
            ("failed", 503),
        ],
    )
    def test_what_the_proxy_refuses(
        self, client: TestClient, doors: Doors, reason: str, status: int
    ) -> None:
        doors.image = ImageRefused(reason)
        assert client.get("/media/images/x").status_code == status


class TestThePreferences:
    @pytest.mark.parametrize(
        "body",
        [
            {"country": "ZZ"},
            {"tv_view": "tonight"},
            {"favorite_channels": ["x"] * 41},
            {"favorite_channels": ["   "]},
            {"favorite_channels": ["c" * 121]},
        ],
    )
    def test_a_change_the_section_cannot_keep_is_refused(
        self, client: TestClient, doors: Doors, body: dict[str, Any]
    ) -> None:
        assert client.patch("/media/preferences", json=body).status_code == 422
        assert _calls(doors, "update") == []

    def test_a_change_reaches_the_door_cleaned(self, client: TestClient, doors: Doors) -> None:
        response = client.patch(
            "/media/preferences",
            json={"country": "de", "favorite_channels": [" ZDF.de", "ZDF.de", "Das.Erste.de"]},
        )
        assert response.status_code == 200
        [change] = _calls(doors, "update")
        assert change.country == "DE"
        assert change.favorite_channels == ["ZDF.de", "Das.Erste.de"]
        assert change.model_fields_set == {"country", "favorite_channels"}

    def test_a_person_s_own_alert_and_genres_reach_the_door(
        self, client: TestClient, doors: Doors
    ) -> None:
        response = client.patch(
            "/media/preferences",
            json={
                "airing_alert_lead_hours": 3,
                "airing_alert_start_hour": 9,
                "airing_alert_end_hour": 23,
                "reminder_lead_minutes": 15,
                "favorite_tv_genres": ["movie", "documentary", "movie"],
                "favorite_cinema_genres": [18, 35, 18],
            },
        )
        assert response.status_code == 200
        [change] = _calls(doors, "update")
        assert (change.airing_alert_lead_hours, change.reminder_lead_minutes) == (3, 15)
        assert (change.airing_alert_start_hour, change.airing_alert_end_hour) == (9, 23)
        # Said once each, in the person's order.
        assert [genre.value for genre in change.favorite_tv_genres] == ["movie", "documentary"]
        assert change.favorite_cinema_genres == [18, 35]

    def test_null_follows_the_instance_again(self, client: TestClient, doors: Doors) -> None:
        response = client.patch(
            "/media/preferences",
            json={
                "airing_alert_lead_hours": None,
                "airing_alert_start_hour": None,
                "airing_alert_end_hour": None,
                "reminder_lead_minutes": None,
            },
        )
        assert response.status_code == 200
        [change] = _calls(doors, "update")
        assert change.airing_alert_lead_hours is None
        assert {"airing_alert_lead_hours", "reminder_lead_minutes"} <= change.model_fields_set

    @pytest.mark.parametrize(
        "body",
        [
            # A window is its two hours: one alone names none.
            {"airing_alert_start_hour": 9},
            {"airing_alert_end_hour": 22},
            {"airing_alert_start_hour": 9, "airing_alert_end_hour": None},
            # No hour left to be told in.
            {"airing_alert_start_hour": 9, "airing_alert_end_hour": 9},
            {"airing_alert_start_hour": 24, "airing_alert_end_hour": 2},
            {"airing_alert_lead_hours": 0},
            {"airing_alert_lead_hours": 49},
            {"reminder_lead_minutes": -1},
            {"reminder_lead_minutes": 121},
            {"favorite_tv_genres": ["western"]},
            {"favorite_cinema_genres": [0]},
            {"favorite_cinema_genres": list(range(1, 32))},
        ],
    )
    def test_what_no_person_can_set_is_refused_before_the_door(
        self, client: TestClient, doors: Doors, body: dict[str, object]
    ) -> None:
        assert client.patch("/media/preferences", json=body).status_code == 422
        assert _calls(doors, "update") == []


def _kept(tmdb_id: int) -> MediaWatchlistItem:
    item = MediaWatchlistItem(
        user_id=USER_ID,
        tmdb_id=tmdb_id,
        title=f"Film {tmdb_id}",
        original_title=None,
        release_date=date(2024, 2, 28),
        poster_path="/poster.jpg",
    )
    item.id = uuid.UUID(int=tmdb_id)
    item.created_at = NOW
    return item


def _airing(start: datetime) -> TvAiringResponse:
    return TvAiringResponse(
        channel=TvChannelResponse(source_id="France2.fr", name="France 2"),
        broadcast=TvBroadcastResponse(
            channel_id="France2.fr",
            start_at=start,
            stop_at=start + timedelta(hours=2),
            title="Film 7",
            genre=TvGenre.MOVIE,
        ),
    )


@pytest.fixture
def shelf(monkeypatch: pytest.MonkeyPatch, doors: Doors) -> dict[str, Any]:
    """The watch list's doors, doubled: the rows a person keeps and what each call asked."""
    held: dict[str, Any] = {
        "rows": [],
        "full": False,
        "on": True,
        "guide": True,
        "kept": [],
        "dropped": [],
    }

    async def find_kept(_db: object, user_id: uuid.UUID, tmdb_id: int) -> object:
        return next((row for row in held["rows"] if row.tmdb_id == tmdb_id), None)

    async def keep_film(_db: object, user_id: uuid.UUID, snapshot: Any) -> MediaWatchlistItem:
        if held["full"]:
            raise WatchlistFull
        held["kept"].append(snapshot)
        return _kept(snapshot.tmdb_id)

    async def drop_film(_db: object, user_id: uuid.UUID, tmdb_id: int) -> bool:
        held["dropped"].append(tmdb_id)
        return True

    async def read_page(
        _db: object, user_id: uuid.UUID, *, offset: int, limit: int
    ) -> tuple[list[MediaWatchlistItem], int]:
        rows = held["rows"][offset : offset + limit]
        return rows, len(held["rows"])

    async def kept_ids(_db: object, user_id: uuid.UUID) -> list[int]:
        return [row.tmdb_id for row in held["rows"]]

    async def airings_of(code: str, tmdb_ids: list[int], *, limit: int = 20) -> GuideAirings | None:
        doors.calls.append(("airings", (code, list(tmdb_ids), limit)))
        if not held["guide"]:
            return None
        exact = held["guide"] != "identifying"
        films = (
            {7: FilmAirings(airings=[_airing(SOON)], total=3 if exact else None)}
            if 7 in tmdb_ids
            else {}
        )
        return GuideAirings(
            films=films, covered_until=COVERED_UNTIL, undecided_from=None if exact else SOON
        )

    async def capability_on(capability: object) -> bool:
        return bool(held["on"])

    for name, double in {
        "find_kept": find_kept,
        "keep_film": keep_film,
        "drop_film": drop_film,
        "read_page": read_page,
        "kept_ids": kept_ids,
        "airings_of": airings_of,
    }.items():
        monkeypatch.setattr(router_module, name, double)
    return held


def _detail(tmdb_id: int) -> FilmDetail:
    return FilmDetail(film=Film(tmdb_id=tmdb_id, title=f"Film {tmdb_id}", poster_path="/p.jpg"))


class TestTheWatchlist:
    def test_cinema_records_have_their_exact_total_without_a_tv_read(
        self, client: TestClient, doors: Doors, shelf: dict[str, Any]
    ) -> None:
        shelf["rows"] = [_kept(7), _kept(8)]

        answer = client.get("/media/watchlist?limit=1").json()

        assert answer["total"] == 2 and answer["limit"] == 1
        # The hours of its broadcasts are on that guide's clock.
        assert (answer["country"], answer["zone"]) == ("FR", None)
        [item] = answer["items"]
        assert item["tmdb_id"] == 7
        assert item["poster_url"].startswith("/api/v1/media/images/")
        assert item["next_airing"] is None
        assert item["airings_total"] is None
        assert _calls(doors, "airings") == []

    def test_switched_off_the_list_stays_readable_without_where_to_see_it(
        self, client: TestClient, doors: Doors, shelf: dict[str, Any]
    ) -> None:
        shelf["rows"], shelf["on"] = [_kept(7)], False

        answer = client.get("/media/watchlist").json()

        assert [item["tmdb_id"] for item in answer["items"]] == [7]
        # Not read: « not known », never « airs nowhere ».
        assert answer["items"][0]["next_airing"] is None
        assert answer["items"][0]["airings_total"] is None
        assert _calls(doors, "airings") == []

    def test_the_ids_are_every_film_kept(self, client: TestClient, shelf: dict[str, Any]) -> None:
        shelf["rows"] = [_kept(7), _kept(8)]

        assert client.get("/media/watchlist/ids").json()["tmdb_ids"] == [7, 8]

    def test_a_film_already_kept_answers_without_reading_tmdb(
        self, client: TestClient, doors: Doors, shelf: dict[str, Any]
    ) -> None:
        shelf["rows"] = [_kept(7)]

        response = client.put("/media/watchlist/7")

        assert response.status_code == 200 and response.json()["tmdb_id"] == 7
        assert _calls(doors, "film") == []

    def test_a_film_is_kept_with_tmdb_s_snapshot(
        self,
        client: TestClient,
        doors: Doors,
        shelf: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def read_film_detail(tmdb_id: int, **asked: Any) -> FilmDetail:
            doors.calls.append(("film", (tmdb_id, asked)))
            return _detail(tmdb_id)

        monkeypatch.setattr(router_module, "read_film_detail", read_film_detail)

        response = client.put("/media/watchlist/9")

        assert response.status_code == 200
        [snapshot] = shelf["kept"]
        assert (snapshot.tmdb_id, snapshot.title, snapshot.poster_path) == (9, "Film 9", "/p.jpg")

    def test_a_full_list_refuses_with_its_ceiling(
        self, client: TestClient, shelf: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def read_film_detail(tmdb_id: int, **asked: Any) -> FilmDetail:
            return _detail(tmdb_id)

        monkeypatch.setattr(router_module, "read_film_detail", read_film_detail)
        shelf["full"] = True

        response = client.put("/media/watchlist/9")

        assert response.status_code == 409
        assert str(MEDIA_WATCHLIST_MAX) in response.json()["detail"]

    @pytest.mark.parametrize(
        ("failure", "status"),
        [(None, 404), (CinemaUnavailable("not_configured"), 503), (TmdbError("timeout"), 503)],
        ids=["unknown-film", "not-set-up", "tmdb-down"],
    )
    def test_a_film_tmdb_cannot_give_is_not_kept(
        self,
        client: TestClient,
        doors: Doors,
        shelf: dict[str, Any],
        failure: Exception | None,
        status: int,
    ) -> None:
        doors.film = failure

        response = client.put("/media/watchlist/9")

        assert response.status_code == status
        assert shelf["kept"] == []

    def test_a_film_is_taken_out(self, client: TestClient, shelf: dict[str, Any]) -> None:
        assert client.delete("/media/watchlist/7").status_code == 204
        assert shelf["dropped"] == [7]

    def test_where_to_see_a_film_reads_the_guide_of_the_person_s_country(
        self, client: TestClient, doors: Doors, shelf: dict[str, Any]
    ) -> None:
        answer = client.get("/media/cinema/films/7/airings").json()

        assert (answer["country"], answer["zone"], answer["total"]) == ("FR", "Europe/Paris", 3)
        # « None » below means « none before the guide's days end », which it says.
        assert answer["covered_until"].startswith("2026-12-03")
        assert answer["airings"][0]["channel"]["source_id"] == "France2.fr"
        # Read, and aired nowhere: exactly none.
        assert client.get("/media/cinema/films/8/airings").json()["total"] == 0

    def test_a_guide_that_could_not_be_read_says_not_known_never_none(
        self, client: TestClient, shelf: dict[str, Any]
    ) -> None:
        shelf["rows"], shelf["guide"] = [_kept(7)], False

        listed = client.get("/media/watchlist").json()["items"][0]
        on_tv = client.get("/media/cinema/films/7/airings").json()

        assert (listed["next_airing"], listed["airings_total"]) == (None, None)
        assert (on_tv["airings"], on_tv["total"]) == ([], None)

    def test_a_film_the_guide_airs_nowhere_counts_zero(
        self, client: TestClient, shelf: dict[str, Any]
    ) -> None:
        shelf["rows"] = [_kept(8)]

        listed = client.get("/media/watchlist").json()["items"][0]

        assert (listed["next_airing"], listed["airings_total"]) == (None, None)


class TestWhatAReadOfTheGuideMayClaim:
    def test_a_guide_still_identifying_its_films_says_what_it_found_without_a_count(
        self, client: TestClient, shelf: dict[str, Any]
    ) -> None:
        shelf["rows"], shelf["guide"] = [_kept(7), _kept(8)], "identifying"

        found, unknown = client.get("/media/watchlist").json()["items"]
        on_tv = client.get("/media/cinema/films/8/airings").json()

        # Found: said, its total not known; not found: not known, never « nowhere ».
        assert found["next_airing"] is None and found["airings_total"] is None
        assert (unknown["next_airing"], unknown["airings_total"]) == (None, None)
        assert (on_tv["airings"], on_tv["total"]) == ([], None)

    def test_the_list_does_not_read_or_publish_a_tv_guide_window(
        self, client: TestClient, shelf: dict[str, Any]
    ) -> None:
        shelf["rows"] = [_kept(8)]

        answer = client.get("/media/watchlist").json()

        assert answer["covered_until"] is None
        assert answer["items"][0]["airings_total"] is None

    def test_a_page_past_any_list_is_refused_never_an_overflow(
        self, client: TestClient, shelf: dict[str, Any]
    ) -> None:
        response = client.get(f"/media/watchlist?offset={MEDIA_WATCHLIST_MAX + 1}")

        assert response.status_code == 422

"""Stream HTTP contracts: typed inputs, detached reads, honest states and image projection."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MEDIA_TMDB_ID_MAX
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media import api_access, stream_router
from src.domains.media.cinema_service import CinemaUnavailable, Genre
from src.domains.media.models import MediaPreferences
from src.domains.media.stream_admission import AdmissionLost
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_jobs import BuildState
from src.domains.media.stream_models import Availability, StreamQuery, StreamWork
from src.domains.media.stream_reads import StreamRead
from src.domains.media.stream_search import StreamSearchResult
from src.domains.media.stream_title_jobs import TitleSearchRead
from src.domains.media.works import WorkRef
from src.domains.users.models import User
from tests.unit.domains.media.test_router import USER_ID, app_for

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 1, tzinfo=UTC)


class Reads:
    """Record the service boundary and assert SQL sessions end before source waits."""

    def __init__(self) -> None:
        self.queries: list[StreamQuery] = []
        self.refs: list[WorkRef] = []
        self.searches: list[tuple[UUID, UUID, str, StreamQuery, int]] = []
        self.open_sessions = 0
        self.failure: Exception | None = None
        self.read = StreamRead(status="preparing", server_now=NOW, retry_after_seconds=2)


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> Reads:
    record = Reads()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession() as db:
            record.open_sessions += 1
            try:
                yield db
            finally:
                record.open_sessions -= 1

    async def preferences(db: AsyncSession, user_id: UUID) -> MediaPreferences:
        assert record.open_sessions == 1 and user_id == USER_ID
        return MediaPreferences(user_id=user_id, country="IT", stream_view="gems", stream_kind="tv")

    async def read(
        query: StreamQuery,
        *,
        generation: str | None,
        offset: int,
        limit: int,
        origin_revision: str | None,
    ) -> StreamRead:
        assert record.open_sessions == 0
        record.queries.append(query)
        if offset and generation is None:
            raise ValueError("Invalid Stream pagination")
        return record.read

    async def detail(ref: WorkRef, *, country: str, language: str) -> WorkDetail | None:
        assert record.open_sessions == 0
        record.refs.append(ref)
        if record.failure:
            raise record.failure
        if ref.tmdb_id == 404:
            return None
        return WorkDetail(
            work=StreamWork(
                ref=ref,
                title="A title",
                poster_path="/a.jpg",
                overview_language="de",
                availability=Availability(
                    ref=ref,
                    country=country,
                    observed_at=NOW,
                    expires_at=NOW + timedelta(seconds=30),
                ),
            ),
            last_episode_runtime_minutes=52,
        )

    async def search(
        user_id: UUID, request_id: UUID, *, text: str, query: StreamQuery, limit: int
    ) -> TitleSearchRead:
        assert record.open_sessions == 0
        record.searches.append((user_id, request_id, text, query, limit))
        if record.failure:
            raise record.failure
        return TitleSearchRead(
            state=BuildState(status="queued", attempt="one", epoch="e", updated=1)
        )

    monkeypatch.setattr(api_access, "get_db_context", session)
    monkeypatch.setattr(api_access, "load_preferences", preferences)
    monkeypatch.setattr(stream_router, "read_stream", read)
    monkeypatch.setattr(api_access, "read_work_detail", detail)
    monkeypatch.setattr(stream_router, "read_title_search", search)
    return record


@pytest.fixture
def client(reads: Reads) -> TestClient:
    return TestClient(app_for(guarded=False))


def test_defaults_and_explicit_all_do_not_rewrite_preferences(
    client: TestClient, reads: Reads
) -> None:
    assert client.get("/media/stream").status_code == 200
    assert reads.queries[-1] == StreamQuery(country="IT", language="fr", view="gems", kind="tv")
    response = client.get(
        "/media/stream?country=cn&view=all&kind=all&genres=movie:28&genres=tv:10765"
    )
    assert response.status_code == 200
    query = reads.queries[-1]
    assert query.country == "CN" and query.kind is None and query.view == "all"
    assert [(g.kind, g.tmdb_id) for g in query.genres] == [("movie", 28), ("tv", 10765)]
    assert response.json()["status"] == "preparing" and response.json()["page"] is None
    assert response.json()["server_now"] == NOW.isoformat().replace("+00:00", "Z")


@pytest.mark.parametrize(
    "query",
    [
        "kind=film",
        "country=ZZ",
        "genres=28",
        "genres=movie:true",
        "genres=movie:0",
        "limit=0",
        "offset=-1",
        "unknown=1",
        "kind=all&view=unknown",
    ],
)
def test_bad_queries_never_reach_source(client: TestClient, reads: Reads, query: str) -> None:
    assert client.get(f"/media/stream?{query}").status_code == 422
    assert reads.queries == []


def test_unpinned_page_is_a_client_error(client: TestClient) -> None:
    assert client.get("/media/stream?offset=20").status_code == 422


@pytest.mark.parametrize(
    "path", ["movie/true", "tv/-1", f"movie/{MEDIA_TMDB_ID_MAX + 1}", "series/4"]
)
def test_bad_work_identity_never_reaches_source(
    client: TestClient, reads: Reads, path: str
) -> None:
    assert client.get(f"/media/stream/works/{path}").status_code == 422
    assert reads.refs == []


def test_detail_keeps_identity_deadline_language_and_missing_episode_duration(
    client: TestClient,
) -> None:
    body = client.get("/media/stream/works/tv/42?country=GB").json()
    assert body["work"]["ref"] == {"kind": "tv", "tmdb_id": 42}
    assert body["work"]["poster_url"].startswith("/api/v1/media/images/")
    assert body["work"]["overview_language"] == "de"
    assert body["work"]["availability"]["country"] == "GB"
    assert body["work"]["availability"]["expires_at"] == "2026-12-01T00:00:30Z"
    assert body["episode_runtime_minutes"] is None and body["last_episode_runtime_minutes"] == 52


@pytest.mark.parametrize(
    ("failure", "status"),
    [(TmdbError("unavailable", 503), 503), (CinemaUnavailable("disabled_by_admin"), 503)],
)
def test_failed_detail_does_not_say_missing(
    client: TestClient, reads: Reads, failure: Exception, status: int
) -> None:
    reads.failure = failure
    assert client.get("/media/stream/works/movie/42").status_code == status


def test_absent_detail_is_404(client: TestClient) -> None:
    assert client.get("/media/stream/works/tv/404").status_code == 404


def test_search_joins_one_owner_scoped_gesture(client: TestClient, reads: Reads) -> None:
    gesture = uuid4()
    response = client.get(
        "/media/stream/search",
        params={"request_id": str(gesture), "q": "  A title  ", "country": "GB"},
    )
    assert response.status_code == 200
    assert response.json()["state"]["status"] == "queued" and response.json()["result"] is None
    assert reads.searches[0][:3] == (USER_ID, gesture, "A title")
    assert reads.searches[0][3].country == "GB"
    assert client.get("/media/stream/search?q=a").status_code == 422
    assert client.get(f"/media/stream/search?request_id={gesture}&q=%20%20").status_code == 422


def test_conflicting_gesture_is_not_a_server_error(client: TestClient, reads: Reads) -> None:
    reads.failure = ValueError("Search gesture inputs differ or are unreadable")
    assert client.get(f"/media/stream/search?request_id={uuid4()}&q=a").status_code == 422


def test_openapi_declares_every_additive_route(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for path in (
        "stream",
        "stream/refresh",
        "stream/platforms",
        "stream/genres",
        "stream/search",
        "stream/works/{kind}/{tmdb_id}",
        "watchlist/works",
        "watchlist/works/ids",
        "watchlist/works/{kind}/{tmdb_id}",
    ):
        assert f"/media/{path}" in paths


def test_authority_outage_never_claims_an_empty_search(client: TestClient, reads: Reads) -> None:
    reads.failure = AdmissionLost()
    response = client.get(f"/media/stream/search?request_id={uuid4()}&q=a")
    assert response.status_code == 200
    body = response.json()
    assert body["reason"] == "authority_unavailable" and body["state"] is None
    assert body["result"] is None and body["retry_after_seconds"] is None


def test_partial_search_keeps_source_failures_and_original_offer_deadline(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref = WorkRef(kind="tv", tmdb_id=1)

    async def partial(
        user_id: UUID, request_id: UUID, *, text: str, query: StreamQuery, limit: int
    ) -> TitleSearchRead:
        return TitleSearchRead(
            state=BuildState(status="succeeded", attempt="one", epoch="e", updated=1),
            result=StreamSearchResult(
                works=(StreamWork(ref=ref, title="Found"),),
                provider_totals={"tv": 20, "movie": None},
                examined=1,
                rejected=0,
                truncated=True,
                offer_failures=(ref,),
                failed_sources=("movie",),
            ),
        )

    monkeypatch.setattr(stream_router, "read_title_search", partial)
    body = client.get(f"/media/stream/search?request_id={uuid4()}&q=a").json()
    assert body["result"]["works"][0]["availability"] is None
    assert body["result"]["works"][0]["platforms"] == []
    assert body["result"]["failed_sources"] == ["movie"] and body["result"]["truncated"]
    assert body["retry_after_seconds"] is None


def test_unsupported_region_and_deferred_are_kept_as_verdicts(
    client: TestClient, reads: Reads
) -> None:
    for status, reason in (("unavailable", "country_unsupported"), ("deferred", "queue_full")):
        reads.read = StreamRead.model_validate(
            {"status": status, "reason": reason, "server_now": NOW}
        )
        body = client.get("/media/stream?country=CN").json()
        assert (body["status"], body["reason"], body["page"]) == (status, reason, None)
        assert reads.queries[-1].country == "CN"


@pytest.mark.parametrize(
    "path", ["stream/genres", "stream/platforms", "stream/works/tv/42", "watchlist/works/ids"]
)
def test_parameterless_reads_refuse_unknown_parameters(client: TestClient, path: str) -> None:
    assert client.get(f"/media/{path}?unexpected=1").status_code == 422


def test_refresh_is_explicit_detached_and_fails_honestly(
    client: TestClient, reads: Reads, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str, str | None, str | None]] = []

    async def refresh(
        *, country: str, language: str, generation: str | None, window: str | None
    ) -> BuildState:
        assert reads.open_sessions == 0
        calls.append((country, language, generation, window))
        if window is not None:
            raise ValueError("A platform refresh requires a kept window")
        raise AdmissionLost()

    monkeypatch.setattr(stream_router, "request_stream_refresh", refresh)
    response = client.post("/media/stream/refresh", json={"country": "gb", "generation": "e:2"})
    assert response.status_code == 200 and response.json()["reason"] == "authority_unavailable"
    assert calls == [("GB", "fr", "e:2", None)]
    assert client.post("/media/stream/refresh", json={"unknown": True}).status_code == 422
    # A platform window is named by its digest; one nobody keeps is refused on that field.
    digest = "a" * 64
    refused = client.post("/media/stream/refresh", json={"country": "gb", "window": digest})
    assert refused.status_code == 422 and calls[-1] == ("GB", "fr", None, digest)
    assert "window" in refused.text
    # Not a digest, or a generation beside it: refused before anything is asked.
    asked = len(calls)
    for body in ({"window": "e:2"}, {"window": digest, "generation": "e:2"}):
        assert (
            client.post("/media/stream/refresh", json={"country": "gb", **body}).status_code == 422
        )
    assert len(calls) == asked


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_genres_keep_namespaces_in_every_account_language(
    reads: Reads,
    monkeypatch: pytest.MonkeyPatch,
    language: str,
) -> None:
    calls: list[tuple[str, str]] = []

    async def genres(kind: str, language: str) -> tuple[Genre, ...]:
        calls.append((kind, language))
        assert reads.open_sessions == 0
        return (Genre(id=28 if kind == "movie" else 10765, name="Source name"),)

    monkeypatch.setattr(stream_router, "read_work_genres", genres)
    app = app_for(guarded=False)
    app.dependency_overrides[get_current_active_session_for_stream] = lambda: User(
        id=USER_ID, language=language
    )
    response = TestClient(app).get("/media/stream/genres")
    assert response.status_code == 200 and calls == [("movie", language), ("tv", language)]
    assert response.json()["movie"][0]["id"] == 28 and response.json()["tv"][0]["id"] == 10765


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/media/stream"),
        ("GET", "/media/stream/platforms"),
        ("GET", "/media/stream/genres"),
        ("GET", "/media/stream/works/tv/42"),
        ("POST", "/media/stream/refresh"),
        ("GET", "/media/stream/search?q=a"),
        ("PUT", "/media/watchlist/works/tv/42"),
        ("DELETE", "/media/watchlist/works/tv/42"),
    ],
)
def test_call_time_switch_closes_new_abilities(
    reads: Reads, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    async def off(capability: object) -> bool:
        return False

    monkeypatch.setattr("src.domains.feature_switches.guard.is_capability_enabled", off)
    assert (
        TestClient(app_for(guarded=True))
        .request(method, path, json={} if method == "POST" else None)
        .status_code
        == 403
    )
    assert not reads.queries and not reads.refs and not reads.searches

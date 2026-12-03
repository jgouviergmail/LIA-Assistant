"""Additive HTTP routes through real personal-record transactions and real Redis references."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.media import api_access, stream_access, stream_references, worklist_router
from src.domains.media import router as media_router
from src.domains.media.cinema import Film, FilmDetail
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import StreamWork
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.stream_references import read_platforms
from src.domains.media.works import WorkRef
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.media.test_stream_reads import Source
from tests.integration.domains.media.test_stream_reads import source as source
from tests.unit.domains.media.test_router import app_for

pytestmark = pytest.mark.integration


async def test_http_list_is_account_scoped_and_movie_series_independent(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = await commit_owner(async_engine, committed_user_ids)
    second = await commit_owner(async_engine, committed_user_ids)
    open_session: ContextVar[bool] = ContextVar("stream_api_test_session", default=False)
    source_reads: list[WorkRef] = []

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            token = open_session.set(True)
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
            finally:
                open_session.reset(token)

    async def detail(ref: WorkRef, *, country: str, language: str) -> WorkDetail:
        assert not open_session.get(), "No SQL transaction may live across the source wait"
        source_reads.append(ref)
        return WorkDetail(work=StreamWork(ref=ref, title=f"Source {ref.key}"))

    async def cinema_detail(tmdb_id: int, *, country_code: str, language: str) -> FilmDetail:
        assert not open_session.get(), "No SQL transaction may live across the source wait"
        return FilmDetail(film=Film(tmdb_id=tmdb_id, title=f"Cinema {tmdb_id}"))

    monkeypatch.setattr(api_access, "get_db_context", session)
    monkeypatch.setattr(worklist_router, "get_db_context", session)
    monkeypatch.setattr(media_router, "get_db_context", session)
    monkeypatch.setattr(api_access, "read_work_detail", detail)
    monkeypatch.setattr(media_router, "read_film_detail", cinema_detail)
    app = app_for(guarded=False)
    user = User(id=first, language="fr")
    app.dependency_overrides[get_current_active_session_for_stream] = lambda: user
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://fixture"
    ) as client:
        for kind in ("movie", "tv"):
            response = await client.put(f"/media/watchlist/works/{kind}/42")
            assert response.status_code == 200
        # A duplicate never re-reads the source and retains the original saving instant.
        before = (await client.get("/media/watchlist/works")).json()
        assert (await client.put("/media/watchlist/works/tv/42")).status_code == 200
        assert (await client.get("/media/watchlist/works")).json() == before
        assert len(source_reads) == 2
        user = User(id=second, language="fr")
        assert (await client.get("/media/watchlist/works/ids")).json()["total"] == 0
        assert (await client.delete("/media/watchlist/works/tv/42")).status_code == 204
        user = User(id=first, language="fr")
        assert (await client.get("/media/watchlist/works/ids")).json()["total"] == 2
        assert (await client.delete("/media/watchlist/works/tv/42")).status_code == 204
        ids = (await client.get("/media/watchlist/works/ids")).json()
        assert ids["refs"] == [{"kind": "movie", "tmdb_id": 42}]
        assert (await client.get("/media/watchlist/ids")).json()["tmdb_ids"] == []
        assert (await client.get("/media/watchlist/works/ids?scope=cinema")).json()["refs"] == []
        assert (await client.put("/media/watchlist/42")).status_code == 200
        assert (await client.get("/media/watchlist/ids")).json()["tmdb_ids"] == [42]
        assert (await client.get("/media/watchlist/works/ids?scope=cinema")).json()["refs"] == ids[
            "refs"
        ]
        assert (await client.delete("/media/watchlist/42")).status_code == 204
        assert (await client.get("/media/watchlist/ids")).json()["tmdb_ids"] == []
        assert (await client.get("/media/watchlist/works/ids")).json() == ids


async def test_provider_reference_cache_keeps_region_language_and_call_time_gate(
    source: Source,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def enabled(capability: object) -> bool:
        return True

    monkeypatch.setattr(stream_access, "is_capability_enabled", enabled)
    monkeypatch.setattr(stream_references, "TmdbClient", source.client)
    source.answer(
        "/watch/providers/movie",
        {"results": [{"provider_id": 119, "provider_name": "Prime", "logo_path": "/a.jpg"}]},
    )
    source.answer("/watch/providers/tv", {"results": []})
    first = await read_platforms(country="FR", language="fr")
    assert first.sources == {"movie": "used", "tv": "empty"}
    assert await read_platforms(country="FR", language="fr") == first
    assert len(source.requests) == 2
    await read_platforms(country="GB", language="fr")
    await read_platforms(country="GB", language="de")
    assert len(source.requests) == 6
    assert [(r.url.params["watch_region"], r.url.params["language"]) for r in source.requests] == [
        ("FR", "fr-FR"),
        ("FR", "fr-FR"),
        ("GB", "fr-FR"),
        ("GB", "fr-FR"),
        ("GB", "de-DE"),
        ("GB", "de-DE"),
    ]
    source.disabled = True
    with pytest.raises(CinemaUnavailable):
        await read_platforms(country="FR", language="fr")
    assert len(source.requests) == 6


async def test_invalid_reference_never_becomes_a_cached_empty_success(
    source: Source, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def enabled(capability: object) -> bool:
        return True

    monkeypatch.setattr(stream_access, "is_capability_enabled", enabled)
    monkeypatch.setattr(stream_references, "TmdbClient", source.client)
    source.answer("/watch/providers/movie", {"results": [{"provider_id": True}]})
    source.answer("/watch/providers/tv", {"results": []})
    response = await read_platforms(country="CN", language="zh-CN")
    assert response.country == "CN" and response.sources == {"movie": "unavailable", "tv": "empty"}
    assert len(response.platforms) == len(PlatformKey)

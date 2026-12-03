"""Additive Stream routes: fast frozen reads and explicit bounded search/refresh gestures."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from redis.exceptions import RedisError

from src.core.exceptions import (
    raise_external_service_fetch_error,
    raise_service_not_set_up,
    raise_unprocessable_entity,
)
from src.core.i18n import normalize_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.api_access import MEDIA_READ, TmdbIdPath, reader, required_detail
from src.domains.media.cinema_service import CinemaUnavailable, read_work_genres
from src.domains.media.schemas import CinemaGenreResponse
from src.domains.media.stream_admission import AdmissionLost
from src.domains.media.stream_api import detail_response, read_response, search_response
from src.domains.media.stream_models import GenreRef, StreamQuery
from src.domains.media.stream_references import PlatformsResponse, read_platforms
from src.domains.media.stream_schemas import (
    NoQuery,
    RegionQuery,
    StreamDetailResponse,
    StreamPageQuery,
    StreamReadResponse,
    StreamRefreshRequest,
    StreamRefreshResponse,
    StreamSearchQuery,
    StreamSearchResponse,
)
from src.domains.media.stream_service import read_stream, read_title_search, request_stream_refresh
from src.domains.media.works import WorkKind, WorkRef
from src.domains.users.models import User

router = APIRouter(prefix="/stream")


class StreamGenresResponse(BaseModel):
    """Each genre reference keeps its provider namespace."""

    movie: list[CinemaGenreResponse] = Field(description="Movie genre choices.")
    tv: list[CinemaGenreResponse] = Field(description="Series genre choices.")


def _genres(values: list[str]) -> tuple[GenreRef, ...]:
    # The query validator has checked the bounded numeric spelling and the namespace.
    return tuple(
        GenreRef.model_validate({"kind": value.split(":")[0], "tmdb_id": int(value.split(":")[1])})
        for value in values
    )


@router.get("", response_model=StreamReadResponse, dependencies=MEDIA_READ)
async def get_stream(
    asked: Annotated[StreamPageQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> StreamReadResponse:
    """Serve a frozen page or an honest preparation state without waiting for a build."""
    code, preferences = await reader(user, asked.country)
    kind = preferences.stream_kind if preferences else None
    if asked.kind is not None:
        kind = None if asked.kind == "all" else asked.kind
    query = StreamQuery(
        country=code,
        language=normalize_language(user.language),
        kind=kind,
        view=asked.view or (preferences.stream_view if preferences else "all"),
        platform=asked.platform,
        genres=_genres(asked.genres),
        origin=asked.origin,
    )
    try:
        result = await read_stream(
            query,
            generation=asked.generation,
            origin_revision=asked.origin_revision,
            offset=asked.offset,
            limit=asked.limit,
        )
    except ValueError:
        raise_unprocessable_entity("Invalid Stream pagination", field="generation")
    return read_response(result)


@router.post("/refresh", response_model=StreamRefreshResponse, dependencies=MEDIA_READ)
async def refresh_stream(
    asked: StreamRefreshRequest,
    _query: Annotated[NoQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> StreamRefreshResponse:
    """Explicitly request a new admitted attempt; rate and cooldown limits still apply."""
    code, _ = await reader(user, asked.country)
    try:
        state = await request_stream_refresh(
            country=code,
            language=normalize_language(user.language),
            generation=asked.generation,
            window=asked.window,
        )
    except CinemaUnavailable as error:
        raise_service_not_set_up("tmdb", error.reason)
    except ValueError:
        if asked.window is not None:
            raise_unprocessable_entity("Invalid retained Stream window", field="window")
        raise_unprocessable_entity("Invalid retained Stream generation", field="generation")
    except AdmissionLost, RedisError:
        return StreamRefreshResponse(reason="authority_unavailable", server_now=datetime.now(UTC))
    return StreamRefreshResponse(state=state, server_now=datetime.now(UTC))


@router.get("/platforms", response_model=PlatformsResponse, dependencies=MEDIA_READ)
async def get_platforms(
    asked: Annotated[RegionQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> PlatformsResponse:
    """Return every brand with regional source metadata and an explicit reference status."""
    code, _ = await reader(user, asked.country)
    try:
        return await read_platforms(country=code, language=normalize_language(user.language))
    except CinemaUnavailable as error:
        raise_service_not_set_up("tmdb", error.reason)


@router.get("/genres", response_model=StreamGenresResponse, dependencies=MEDIA_READ)
async def get_genres(
    _asked: Annotated[NoQuery, Query()], user: User = Depends(get_current_active_session_for_stream)
) -> StreamGenresResponse:
    """Read both validated references; never substitute a movie genre for a series genre."""
    language = normalize_language(user.language)
    try:
        movies = await read_work_genres("movie", language)
        series = await read_work_genres("tv", language)
    except CinemaUnavailable as error:
        raise_service_not_set_up("tmdb", error.reason)
    except TmdbError as error:
        raise_external_service_fetch_error("tmdb", error.reason, error.status)
    return StreamGenresResponse(
        movie=[CinemaGenreResponse(id=g.id, name=g.name) for g in movies],
        tv=[CinemaGenreResponse(id=g.id, name=g.name) for g in series],
    )


@router.get("/works/{kind}/{tmdb_id}", response_model=StreamDetailResponse, dependencies=MEDIA_READ)
async def get_work(
    kind: WorkKind,
    tmdb_id: TmdbIdPath,
    asked: Annotated[RegionQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> StreamDetailResponse:
    """Read metadata and offers independently, including works outside the selection."""
    code, _ = await reader(user, asked.country)
    detail = await required_detail(WorkRef(kind=kind, tmdb_id=tmdb_id), country=code, user=user)
    return detail_response(detail, now=datetime.now(UTC))


@router.get("/search", response_model=StreamSearchResponse, dependencies=MEDIA_READ)
async def search_titles(
    asked: Annotated[StreamSearchQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> StreamSearchResponse:
    """Enqueue or read the same owner-scoped title gesture; no model is involved."""
    code, _ = await reader(user, asked.country)
    try:
        result = await read_title_search(
            user.id,
            asked.request_id,
            text=asked.q,
            query=StreamQuery(
                country=code, language=normalize_language(user.language), kind=asked.kind
            ),
            limit=asked.limit,
        )
    except CinemaUnavailable as error:
        raise_service_not_set_up("tmdb", error.reason)
    except ValueError:
        raise_unprocessable_entity(
            "Search gesture inputs differ or are unreadable", field="request_id"
        )
    except AdmissionLost, RedisError:
        return StreamSearchResponse(reason="authority_unavailable", server_now=datetime.now(UTC))
    return search_response(result, now=datetime.now(UTC))

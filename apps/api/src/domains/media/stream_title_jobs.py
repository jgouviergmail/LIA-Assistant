"""Owner-scoped encrypted title-search inputs/results, executed under global Stream admission."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis

from src.core.config import settings
from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_STREAM_SEARCH_MAX,
    MEDIA_STREAM_SEARCH_PREFIX,
)
from src.core.security import decrypt_data, encrypt_data
from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media.stream_access import ensure_stream_available
from src.domains.media.stream_admission import AdmissionAuthority, stream_authority
from src.domains.media.stream_jobs import BuildState, StreamJobKey, StreamOwner
from src.domains.media.stream_models import StreamQuery
from src.domains.media.stream_search import StreamSearchResult, search_stream_titles


class TitleRequest(BaseModel):
    """Immutable search inputs: UUID reuse cannot replace the original gesture."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    user_id: UUID = Field(description="Authenticated request owner, set by the server.")
    request_id: UUID = Field(description="Stable search gesture, retained across polling.")
    text: str = Field(
        min_length=1,
        max_length=MEDIA_FILM_SEARCH_MAX_CHARS,
        description="Explicit title to search.",
    )
    query: StreamQuery = Field(description="Region, language and requested kind.")
    limit: int = Field(
        ge=1, le=MEDIA_STREAM_SEARCH_MAX, description="Distinct work bound, published to callers."
    )

    @property
    def source(self) -> str:
        """Name this request within its owner's cache scope, without exposing title text."""
        return f"{self.user_id}:{self.request_id}"


class TitleSearchRead(BaseModel):
    """A retained search result or its explicit job state; neither polling nor empty restarts work."""

    state: BuildState = Field(description="Global authority's retained job outcome.")
    result: StreamSearchResult | None = Field(
        default=None, description="The completed or partial title reading."
    )


async def _read_private[M: BaseModel](redis: Redis, key: str, model: type[M]) -> M | None:
    raw = await redis.get(key)
    if not isinstance(raw, str):
        return None
    try:
        return model.model_validate_json(decrypt_data(raw))
    except ValueError:
        return None


async def request_title_search(
    user_id: UUID, request_id: UUID, *, text: str, query: StreamQuery, limit: int
) -> TitleSearchRead:
    """Enqueue or read an owner's gesture; the service starts the shared drain after this door."""
    await ensure_stream_available()
    request = TitleRequest(
        user_id=user_id, request_id=request_id, text=text.strip(), query=query, limit=limit
    )
    authority = await stream_authority()
    key = f"{MEDIA_STREAM_SEARCH_PREFIX}:{request.source}"
    await authority.redis.set(
        key,
        encrypt_data(request.model_dump_json()),
        ex=settings.media_stream_retention_seconds,
        nx=True,
    )
    original = await _read_private(authority.redis, key, TitleRequest)
    if original != request:
        raise ValueError("Search gesture inputs differ or are unreadable")
    job = StreamJobKey(
        kind="search", country=query.country, language=query.language, source=request.source
    )
    state = await authority.enqueue(job)
    result = await _read_private(authority.redis, f"{key}:result", StreamSearchResult)
    return TitleSearchRead(state=state, result=result)


async def execute_title_search(
    authority: AdmissionAuthority, owner: StreamOwner, client: TmdbClient
) -> bool:
    """Search with an admitted client, then publish only while the owning request still exists."""
    key = f"{MEDIA_STREAM_SEARCH_PREFIX}:{owner.job.source}"
    request = await _read_private(authority.redis, key, TitleRequest)
    if (
        request is None
        or request.source != owner.job.source
        or request.query.country != owner.job.country
        or request.query.language != owner.job.language
    ):
        return False
    result = await search_stream_titles(
        request.text, query=request.query, limit=request.limit, client=client
    )
    await ensure_stream_available()
    output = f"{key}:result"
    return await authority.publish(
        owner,
        {output: encrypt_data(result.model_dump_json())},
        immutable=(output,),
        required=(key,),
    )

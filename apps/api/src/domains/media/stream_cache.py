"""Immutable Stream generations and atomic pointers, retaining the last complete result."""

from __future__ import annotations

from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.asyncio import Redis

from src.core.constants import MEDIA_TMDB_CACHE_PREFIX
from src.core.i18n_types import Language
from src.domains.media.stream_admission import AdmissionAuthority
from src.domains.media.stream_jobs import StreamOwner
from src.domains.media.stream_models import StreamSnapshot
from src.domains.media.works import WorkRef


def _head(country: str, language: Language) -> str:
    return f"{MEDIA_TMDB_CACHE_PREFIX}:stream:catalogue:{country}:{language}"


def _generation_key(country: str, language: Language, generation: str) -> str:
    return f"{_head(country, language)}:generation:{sha256(generation.encode()).hexdigest()}"


async def read_snapshot(
    redis: Redis,
    *,
    country: str,
    language: Language,
    generation: str | None = None,
    complete: bool = False,
) -> StreamSnapshot | None:
    """Read retained facts only; neither source calls nor freshness renewal happen here."""
    if generation is None:
        pointer = await redis.get(
            f"{_head(country,language)}:{'complete' if complete else 'latest'}"
        )
        if not isinstance(pointer, str):
            return None
        generation = pointer
    raw = await redis.get(_generation_key(country, language, generation))
    if raw is None:
        return None
    try:
        result = StreamSnapshot.model_validate_json(raw)
    except ValidationError:
        return None
    if result.generation != generation or result.country != country or result.language != language:
        return None
    return result


async def publish_snapshot(
    authority: AdmissionAuthority, owner: StreamOwner, snapshot: StreamSnapshot
) -> bool:
    """Publish a generation once, after verifying the exact current epoch/fence/token."""
    if (
        owner.job.kind != "catalogue"
        or snapshot.generation != f"{owner.epoch}:{owner.fence}"
        or snapshot.country != owner.job.country
        or snapshot.language != owner.job.language
        or not snapshot.observations()
    ):
        return False
    key = _generation_key(snapshot.country, snapshot.language, snapshot.generation)
    head = _head(snapshot.country, snapshot.language)
    writes = {key: snapshot.model_dump_json(), f"{head}:latest": snapshot.generation}
    if not snapshot.failed_sources:
        writes[f"{head}:complete"] = snapshot.generation
    return await authority.publish(owner, writes, immutable=(key,))


class OriginFact(BaseModel):
    """Actual source origin, keyed by namespace as well as number."""

    model_config = ConfigDict(frozen=True)
    ref: WorkRef = Field(description="Typed work identity.")
    countries: tuple[str, ...] = Field(
        description="Actual source countries, never inferred language."
    )


class OriginSnapshot(BaseModel):
    """One fixed origin revision belongs to precisely one catalogue generation."""

    model_config = ConfigDict(frozen=True)
    generation: str = Field(description="Catalogue generation this revision describes.")
    revision: str = Field(description="Origin-job epoch and fence.")
    facts: tuple[OriginFact, ...] = Field(
        description="Known countries for works in that generation."
    )
    unread: int = Field(ge=0, description="Exact number of works without a country fact.")


def _origin_key(country: str, language: Language, generation: str) -> str:
    return f"{_generation_key(country,language,generation)}:origins"


async def read_origins(
    redis: Redis, snapshot: StreamSnapshot, *, revision: str | None = None
) -> OriginSnapshot | None:
    """Read a frozen revision or its latest pointer, without changing the source generation."""
    head = _origin_key(snapshot.country, snapshot.language, snapshot.generation)
    if revision is None:
        raw_revision = await redis.get(head)
        if not isinstance(raw_revision, str):
            return None
        revision = raw_revision
    raw = await redis.get(f"{head}:{sha256(revision.encode()).hexdigest()}")
    if raw is None:
        return None
    try:
        result = OriginSnapshot.model_validate_json(raw)
    except ValidationError:
        return None
    return (
        result if result.generation == snapshot.generation and result.revision == revision else None
    )


async def publish_origins(
    authority: AdmissionAuthority, owner: StreamOwner, snapshot: OriginSnapshot
) -> bool:
    """Publish only this origin owner's generation and revision, immutably."""
    if (
        owner.job.kind != "origins"
        or snapshot.generation != owner.job.source
        or snapshot.revision != f"{owner.epoch}:{owner.fence}"
    ):
        return False
    head = _origin_key(owner.job.country, owner.job.language, snapshot.generation)
    key = f"{head}:{sha256(snapshot.revision.encode()).hexdigest()}"
    return await authority.publish(
        owner,
        {key: snapshot.model_dump_json(), head: snapshot.revision},
        immutable=(key,),
        required=(_generation_key(owner.job.country, owner.job.language, snapshot.generation),),
    )
